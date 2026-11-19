import subprocess
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import markdown
import nh3
from flask import (
    Blueprint,
    Flask,
    Response,
    abort,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
)

from brain_browser.config import load_config
from brain_browser.imaging import (
    UnsupportedStack,
    contrast_range,
    read_slice,
    slice_png,
    stack_info,
)
from brain_browser.layout import Derivative, find_derivative, list_derivatives, rawdata_sidecars
from brain_browser.logs import Commit, find_commit, find_result, read_log, trim_log
from brain_browser.metadata import MetadataError, read_slice_table, read_stack_metadata
from brain_browser.plot import registration_plot
from brain_browser.qc import STATUSES, VERDICTS, QCReadError, QCRecord, read_qc, status, write_qc


def derivative_url(exp: str, d: Derivative) -> str:
    """The URL this app links to for one derivative's own review page."""
    segments = (exp, d.subject, d.session, d.datatype, d.name)
    return "/e/" + "/".join(quote(s, safe="") for s in segments) + "/"


def _render_sidecar(path: Path) -> str:
    """Markdown-rendered sidecar text, sanitized against an HTML
    allowlist - the sidecar is freeform prose someone wrote, not
    trusted markup. Sanitizing the *rendered* output, rather than
    escaping `<`/`>` in the source text first, is what catches both a
    literal `<script>` typed into the source and a `javascript:` URI
    smuggled in through Markdown's own link syntax (`[text](javascript:...)`),
    since the latter has no angle brackets in the source for an
    escaping pass to find - the `<a href="...">` tag only exists after
    Markdown generates it."""
    text = path.read_text(encoding="utf-8", errors="replace")
    html = markdown.markdown(text)
    return nh3.clean(html)


def _format_timestamp(iso: str) -> str:
    """A human-readable rendering of a QCRecord.updated timestamp, e.g.
    "2026-10-26 14:47 UTC" instead of the raw microsecond-precision
    ISO-8601 string write_qc stores. Falls back to the raw string on a
    hand-edited value that isn't parseable - read_qc doesn't validate
    `updated`'s format the way it does `verdict`/`notes`, so this can't
    assume it's always well-formed."""
    try:
        return datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        return iso


@dataclass
class ChannelDataset:
    """Fields exposed to review.js via data-* attributes/.dataset on
    the channel's <div> - field names here are exactly what review.js
    reads back (e.g. n_slices -> data-n-slices -> panel.dataset.nSlices)."""

    n_slices: int
    slice_base: str
    contrast_base: str


@dataclass
class ChannelInfo:
    """One channel's entry in the review page's viewer. name/error are
    rendered as ordinary template text; dataset - absent when error is
    set, since there's no image for JS to act on - becomes that
    channel's data-* attributes."""

    name: str
    error: str | None = None
    dataset: ChannelDataset | None = None


@dataclass
class DerivativeRow:
    """One row of the overview page - the table and grid views both
    iterate the same list of these."""

    derivative: Derivative
    url: str
    status: str
    notes: str
    commit: Commit | None
    thumb_url: str | None
    open_folder_url: str


def create_app(config_path: Path) -> Flask:
    app = Flask(__name__)
    app.config["EXPERIMENTS"] = {e.name: e for e in load_config(config_path)}

    @app.context_processor
    def inject_experiments():
        return {"experiments": current_app.config["EXPERIMENTS"].values()}

    def _get_available_experiment(exp):
        experiment = current_app.config["EXPERIMENTS"].get(exp)
        if experiment is None or not experiment.available:
            abort(404)
        return experiment

    def _get_derivative(exp, subject, session, datatype, name):
        """Experiment + Derivative for a set of URL segments, or 404 -
        shared by every route below that takes these same five
        segments, so the 404 behavior only has to be right in one
        place."""
        experiment = _get_available_experiment(exp)
        derivative = find_derivative(
            experiment.path, subject, session, datatype, name
        )
        if derivative is None:
            abort(404)
        return experiment, derivative

    @app.route("/")
    def index():
        experiments = current_app.config["EXPERIMENTS"]
        first_available = next(
            (e for e in experiments.values() if e.available), None
        )
        if first_available is None:
            return render_template("base.html")
        return redirect(f"/e/{quote(first_available.name, safe='')}/")

    @app.route("/e/<exp>/")
    def overview(exp):
        experiment = _get_available_experiment(exp)

        view = request.args.get("view", "table")
        derivatives = list_derivatives(experiment.path)

        rows = []
        status_counts = Counter()
        for d in derivatives:
            # status() and this both read qc.json separately - two reads
            # per row (and, on a corrupt file, status() raises nothing
            # while this does, so the row still renders with empty
            # notes). Fine at this app's expected scale (dozens of
            # derivatives per experiment root); revisit if this page's
            # read volume ever actually matters.
            d_status = status(d)
            status_counts[d_status] += 1

            try:
                notes = read_qc(d.path).notes
            except QCReadError:
                notes = ""

            log_path = d.log_path()
            commit = find_commit(read_log(log_path)) if log_path else None

            channels = d.channels()
            first_channel = next(iter(channels), None)
            url = derivative_url(exp, d)

            rows.append(
                DerivativeRow(
                    derivative=d,
                    url=url,
                    status=d_status,
                    notes=notes[:80],
                    commit=commit,
                    thumb_url=(
                        f"{url}thumb/{quote(first_channel, safe='')}.png"
                        if first_channel
                        else None
                    ),
                    open_folder_url=f"{url}open-folder",
                )
            )

        return render_template(
            "overview.html",
            exp=exp,
            view=view,
            rows=rows,
            # A plain Counter iterates in whatever order statuses were
            # first encountered walking `derivatives`, which varies run
            # to run - listing in a fixed order instead so the summary
            # line doesn't shuffle around.
            status_counts=[
                (s, status_counts[s]) for s in STATUSES if status_counts[s]
            ],
        )

    # Every route below operates on one derivative, addressed by the
    # same five URL segments - grouped under one Blueprint so that
    # shared prefix is written once instead of once per route.
    derivative_bp = Blueprint(
        "derivative",
        __name__,
        url_prefix="/e/<exp>/<subject>/<session>/<datatype>/<name>",
    )

    @derivative_bp.route("/thumb/<channel>.png")
    def thumb(exp, subject, session, datatype, name, channel):
        _, derivative = _get_derivative(exp, subject, session, datatype, name)

        channels = derivative.channels()
        if channel not in channels:
            abort(404)

        try:
            info = stack_info(channels[channel])
            png = slice_png(channels[channel], info.n_slices // 2)
        except UnsupportedStack as e:
            return Response(str(e), status=422, mimetype="text/plain")

        return Response(png, mimetype="image/png")

    @derivative_bp.route("/")
    def review(exp, subject, session, datatype, name):
        experiment, derivative = _get_derivative(
            exp, subject, session, datatype, name
        )
        review_url = derivative_url(exp, derivative)

        derivatives = list_derivatives(experiment.path)
        keys = [d.key for d in derivatives]
        idx = keys.index(derivative.key)
        prev_url = derivative_url(exp, derivatives[idx - 1]) if idx > 0 else None
        next_url = (
            derivative_url(exp, derivatives[idx + 1])
            if idx < len(derivatives) - 1
            else None
        )

        channel_info = []
        max_slices = 0
        for channel_name, path in derivative.channels().items():
            try:
                info = stack_info(path)
            except UnsupportedStack as e:
                channel_info.append(ChannelInfo(name=channel_name, error=str(e)))
                continue
            max_slices = max(max_slices, info.n_slices)
            channel_info.append(
                ChannelInfo(
                    name=channel_name,
                    dataset=ChannelDataset(
                        n_slices=info.n_slices,
                        slice_base=f"{review_url}slice/{quote(channel_name, safe='')}/",
                        contrast_base=f"{review_url}contrast/{quote(channel_name, safe='')}/",
                    ),
                )
            )

        # A missing or unreadable file shows as a message on the page
        # rather than its section silently disappearing, so a folder with
        # bad contents is visible as a problem.
        metadata, metadata_problem = None, "no metadata found"
        if (metadata_path := derivative.metadata_path()) is not None:
            try:
                metadata = read_stack_metadata(metadata_path)
            except MetadataError as e:
                metadata_problem = str(e)

        plot_svg, slice_table_problem = None, "no slices.csv found"
        if (slice_table_path := derivative.slice_table_path()) is not None:
            try:
                plot_svg = registration_plot(
                    read_slice_table(slice_table_path),
                    frames_per_slice=metadata.frames_per_slice if metadata else None,
                )
            except MetadataError as e:
                slice_table_problem = str(e)

        sidecars_html = [
            _render_sidecar(p)
            for p in rawdata_sidecars(experiment.path, subject, session, datatype)
        ]

        log_path = derivative.log_path()
        commit = result = log_text = None
        if log_path is not None:
            full_text = read_log(log_path)
            commit, result = find_commit(full_text), find_result(full_text)
            log_text = trim_log(full_text)
        # A newer run that failed (or never finished) may have left the
        # folder's outputs from an older run, or only partly overwritten,
        # so nothing else on the page can be trusted to match this log.
        run_failed = log_path is not None and (
            result is None or not result.startswith("SUCCESS")
        )

        try:
            record = read_qc(derivative.path)
            qc_unreadable = False
        except QCReadError:
            record = QCRecord()
            qc_unreadable = True

        return render_template(
            "review.html",
            derivative=derivative,
            review_url=review_url,
            prev_url=prev_url,
            next_url=next_url,
            channel_info=channel_info,
            max_slices=max_slices,
            sidecars_html=sidecars_html,
            metadata=metadata,
            metadata_problem=metadata_problem,
            plot_svg=plot_svg,
            slice_table_problem=slice_table_problem,
            commit=commit,
            result=result,
            run_failed=run_failed,
            log_text=log_text,
            record=record,
            updated_display=_format_timestamp(record.updated) if record.updated else "never",
            qc_unreadable=qc_unreadable,
            verdicts=VERDICTS,
            status=status(derivative),
        )

    @derivative_bp.route("/slice/<channel>/<int:index>.png")
    def slice_image(exp, subject, session, datatype, name, channel, index):
        _, derivative = _get_derivative(exp, subject, session, datatype, name)

        channels = derivative.channels()
        if channel not in channels:
            abort(404)

        # Manual contrast mode: both low and high given means render with
        # that fixed range instead of recomputing one for this slice.
        # Anything else (one given but not the other, or not a number) is
        # a malformed request, not a 422 - that status is for the stack
        # itself being unreadable/unsupported, a separate failure mode.
        contrast = None
        low, high = request.args.get("low"), request.args.get("high")
        if low is not None or high is not None:
            try:
                contrast = (float(low), float(high))
            except (TypeError, ValueError):
                abort(400)

        try:
            # stack_info validates the file's overall shape; slice_png
            # alone wouldn't catch an unsupported shape - it reads
            # whatever page is at `index` regardless of whether the
            # stack as a whole makes sense.
            stack_info(channels[channel])
            png = slice_png(channels[channel], index, contrast=contrast)
        except IndexError:
            abort(404)
        except UnsupportedStack as e:
            return Response(str(e), status=422, mimetype="text/plain")

        return Response(png, mimetype="image/png")

    @derivative_bp.route("/contrast/<channel>/<int:index>.json")
    def slice_contrast(exp, subject, session, datatype, name, channel, index):
        """What auto mode would pick for one slice - used to seed manual
        mode's starting min/max when the user switches a channel to it."""
        _, derivative = _get_derivative(exp, subject, session, datatype, name)

        channels = derivative.channels()
        if channel not in channels:
            abort(404)

        try:
            stack_info(channels[channel])
            arr = read_slice(channels[channel], index)
        except IndexError:
            abort(404)
        except UnsupportedStack as e:
            return Response(str(e), status=422, mimetype="text/plain")

        low, high = contrast_range(arr)
        return jsonify(low=round(low), high=round(high))

    @derivative_bp.route("/open-folder", methods=["POST"])
    def open_folder(exp, subject, session, datatype, name):
        """Opens the derivative's folder in Finder using `open`
        (this is macOS only for now; Linux/Windows equivalents to be
        added when we are in a position to test them)."""
        _, derivative = _get_derivative(exp, subject, session, datatype, name)
        subprocess.run(["open", str(derivative.path)])
        return Response(status=204)

    @derivative_bp.route("/qc", methods=["POST"])
    def save_qc(exp, subject, session, datatype, name):
        _, derivative = _get_derivative(exp, subject, session, datatype, name)

        verdict = request.form.get("verdict", "")
        # Distinguishes "notes" being omitted from the POST body (any
        # future caller other than today's form, e.g. a verdict-only
        # quick-set control) from it being submitted as an empty string
        # (the user deliberately cleared the textarea) - only the
        # latter should actually erase existing notes.
        notes = request.form.get("notes")
        if notes is None:
            try:
                notes = read_qc(derivative.path).notes
            except QCReadError:
                notes = ""
        try:
            write_qc(derivative.path, verdict, notes)
        except ValueError:
            abort(400)

        return redirect(derivative_url(exp, derivative), code=303)

    app.register_blueprint(derivative_bp)

    return app
