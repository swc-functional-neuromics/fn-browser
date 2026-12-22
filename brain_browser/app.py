import re
import subprocess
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
from werkzeug.routing import BaseConverter

from brain_browser.config import Experiment, load_config
from brain_browser.imaging import (
    UnsupportedStack,
    contrast_range,
    read_slice,
    slice_png,
    stack_info,
)
from brain_browser.layout import (
    HCR_SUFFIX,
    STACK_SUFFIX,
    FileSummary,
    HcrImages,
    ImageKey,
    Stack,
    find_hcr,
    find_stack,
    list_hcr,
    list_stacks,
    list_subjects,
)
from brain_browser.logs import (
    Commit,
    find_commit,
    find_result,
    read_log,
    run_failed,
    trim_log,
)
from brain_browser.metadata import MetadataError, read_slice_table, read_stack_metadata
from brain_browser.plot import registration_plot
from brain_browser.qc import (
    VERDICTS,
    QCReadError,
    QCRecord,
    read_qc,
    record_status,
    status,
    write_qc,
)

# Shown on the overview page in place of a QC status, for a stack with no
# images because its run failed.
PIPELINE_FAILED = "pipeline failed"


# Every review page's URL has the same shape, so these pick the page from how
# the last part ends: <zstack:name> or <hcr:name> in a route.
class ZStackConverter(BaseConverter):
    regex = "[^/]+" + re.escape(STACK_SUFFIX)


class HcrConverter(BaseConverter):
    regex = "[^/]+" + re.escape(HCR_SUFFIX)


def image_url(exp: str, key: ImageKey) -> str:
    """The URL of one item's review page, shaped like its location under
    rawdata/."""
    return "/e/" + "/".join(quote(part, safe="") for part in (exp, *key)) + "/"


def subject_url(exp: str, subject: str) -> str:
    """The experiment's page, scrolled to this subject with its row open."""
    return f"/e/{quote(exp, safe='')}/?open={quote(subject, safe='')}#open-subject"


def open_folder_url(exp: str, subject: str) -> str:
    """Where a page's "Open folder" button posts to: it opens the whole
    subject's folder, whichever page it's on."""
    return f"/e/{quote(exp, safe='')}/{quote(subject, safe='')}/open-folder"


def _run_label(item: Stack | HcrImages) -> str:
    """What the item's file names add to its subject and session, e.g.
    "run-02", or "" when they add nothing."""
    folders = item.subject.split("_") + item.session.split("_")
    return "_".join(part for part in item.prefix.split("_") if part not in folders)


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
class StackRow:
    """One z-stack on the overview page."""

    stack: Stack
    url: str
    status: str
    latest_run_failed: bool
    notes: str
    commit: Commit | None
    thumb_url: str | None


@dataclass
class HcrRow:
    """One set of HCR images on the overview page."""

    images: HcrImages
    url: str
    status: str
    notes: str
    n_files: int
    size: int


@dataclass
class HcrFile:
    """One line of the HCR review page's file list."""

    name: str
    size: int


@dataclass
class QCForm:
    """What the QC form shared by every review page needs."""

    url: str
    record: QCRecord
    unreadable: bool
    updated_display: str


@dataclass
class NavLink:
    """A link from one review page to another."""

    url: str
    label: str


@dataclass
class ReviewNav:
    """A review page's links to everything around it."""

    experiment: str
    subject: str
    subject_url: str
    # The neighbours holding the same kind of data, in the overview's order.
    prev: NavLink | None
    next: NavLink | None
    # The same subject's data of the other kind.
    related: list[NavLink]


@dataclass
class FolderRow:
    """One <datatype> folder within a subject's details."""

    session: str
    datatype: str
    stacks: list[StackRow]
    hcr: list[HcrRow]
    unprocessed: list[str]
    others: list[FileSummary]


@dataclass
class SubjectRow:
    """One subject on the overview page."""

    name: str
    open_folder_url: str
    folders: list[FolderRow]


@dataclass
class ExperimentRow:
    """One experiment on the overview page. It has no subjects if its
    folder can't be found."""

    name: str
    available: bool
    subjects: list[SubjectRow]


def _file_size(n_bytes: int) -> str:
    """In powers of 1000, as Finder shows it, e.g. "4.7 GB"."""
    if n_bytes >= 1e9:
        return f"{n_bytes / 1e9:.1f} GB"
    elif n_bytes >= 1e6:
        return f"{n_bytes / 1e6:.1f} MB"
    elif n_bytes >= 1e3:
        return f"{n_bytes / 1e3:.1f} kB"
    else:
        return f"{n_bytes} bytes"


def _qc_form(review_url: str, path: Path) -> QCForm:
    try:
        record, unreadable = read_qc(path), False
    except QCReadError:
        record, unreadable = QCRecord(), True
    return QCForm(
        url=f"{review_url}qc",
        record=record,
        unreadable=unreadable,
        updated_display=_format_timestamp(record.updated) if record.updated else "never",
    )


def _save_qc(path: Path, review_url: str) -> Response:
    """Write the submitted QC form to `path`, then return to its page."""
    verdict = request.form.get("verdict", "")
    # Distinguishes "notes" being omitted from the POST body (any
    # future caller other than today's form, e.g. a verdict-only
    # quick-set control) from it being submitted as an empty string
    # (the user deliberately cleared the textarea) - only the
    # latter should actually erase existing notes.
    notes = request.form.get("notes")
    if notes is None:
        try:
            notes = read_qc(path).notes
        except QCReadError:
            notes = ""
    try:
        write_qc(path, verdict, notes)
    except ValueError:
        abort(400)
    return redirect(review_url, code=303)


def _hcr_row(exp: str, images: HcrImages) -> HcrRow:
    try:
        notes = read_qc(images.qc_path()).notes
    except QCReadError:
        notes = ""
    files = images.images()
    return HcrRow(
        images=images,
        url=image_url(exp, images.key),
        status=str(record_status(images.qc_path())),
        notes=notes,
        n_files=len(files),
        size=sum(f.stat().st_size for f in files),
    )


def _stack_row(exp: str, stack: Stack) -> StackRow:
    # status() and this both read the QC record separately - two reads per
    # stack (and, on a corrupt file, status() raises nothing while this
    # does, so the stack still renders with empty notes). Fine at this
    # app's expected scale (dozens of stacks per experiment root).
    try:
        notes = read_qc(stack.qc_path()).notes
    except QCReadError:
        notes = ""

    label = str(status(stack))
    commit = None
    failed = False
    if (log_path := stack.log_path()) is not None:
        log = read_log(log_path)
        commit = find_commit(log)
        failed = run_failed(find_result(log))

    url = image_url(exp, stack.key)
    first_channel = next(iter(stack.channels()), None)
    # With images present, a failed run is shown beside the verdict, not
    # instead of it: the pipeline refuses to overwrite existing outputs and
    # logs that as a failure, which leaves the images and their verdict valid.
    if failed and first_channel is None:
        label, failed = PIPELINE_FAILED, False
    return StackRow(
        stack=stack,
        url=url,
        status=label,
        latest_run_failed=failed,
        notes=notes,
        commit=commit,
        thumb_url=(
            f"{url}thumb/{quote(first_channel, safe='')}.png" if first_channel else None
        ),
    )


def _experiment_row(experiment: Experiment) -> ExperimentRow:
    exp = experiment.name
    subjects = []
    for subject in list_subjects(experiment.path):
        folders = [
            FolderRow(
                session=folder.session,
                datatype=folder.datatype,
                stacks=[_stack_row(exp, s) for s in folder.stacks],
                hcr=[_hcr_row(exp, h) for h in folder.hcr],
                unprocessed=folder.unprocessed(),
                others=folder.other_files(),
            )
            for folder in subject.folders
        ]
        subjects.append(
            SubjectRow(
                name=subject.name,
                open_folder_url=open_folder_url(exp, subject.name),
                folders=folders,
            )
        )
    return ExperimentRow(name=exp, available=experiment.available, subjects=subjects)


def _session_label(item: Stack | HcrImages) -> str:
    """e.g. "ses-001", or "ses-001 (run-02)"."""
    run = _run_label(item)
    return f"{item.session} ({run})" if run else item.session


def _review_nav(experiment: Experiment, item: Stack | HcrImages) -> ReviewNav:
    exp = experiment.name
    same_kind, other_kind = list_stacks(experiment.path), list_hcr(experiment.path)
    if isinstance(item, HcrImages):
        same_kind, other_kind = other_kind, same_kind

    def neighbour(index: int) -> NavLink | None:
        if not 0 <= index < len(same_kind):
            return None
        other = same_kind[index]
        # Another session or run of this subject is named by that instead.
        label = _session_label(other) if other.subject == item.subject else other.subject
        return NavLink(image_url(exp, other.key), label)

    index = [i.key for i in same_kind].index(item.key)
    return ReviewNav(
        experiment=exp,
        subject=item.subject,
        subject_url=subject_url(exp, item.subject),
        prev=neighbour(index - 1),
        next=neighbour(index + 1),
        related=[
            NavLink(image_url(exp, other.key), _session_label(other))
            for other in other_kind
            if other.subject == item.subject
        ],
    )


def create_app(config_path: Path) -> Flask:
    app = Flask(__name__)
    app.add_template_filter(_file_size, "file_size")
    app.url_map.converters.update(zstack=ZStackConverter, hcr=HcrConverter)
    app.config["EXPERIMENTS"] = {e.name: e for e in load_config(config_path)}

    def _get_available_experiment(exp):
        experiment = current_app.config["EXPERIMENTS"].get(exp)
        if experiment is None or not experiment.available:
            abort(404)
        return experiment

    def _get_stack(exp, subject, session, datatype, name):
        """Experiment + Stack for a set of URL segments, or 404 -
        shared by every route below that takes these same five
        segments, so the 404 behavior only has to be right in one
        place."""
        experiment = _get_available_experiment(exp)
        stack = find_stack(experiment.path, ImageKey(subject, session, datatype, name))
        if stack is None:
            abort(404)
        return experiment, stack

    @app.route("/")
    def index():
        """Every experiment's subjects, grouped by experiment."""
        experiments = [
            _experiment_row(e) for e in current_app.config["EXPERIMENTS"].values()
        ]
        return render_template("overview.html", experiments=experiments)

    @app.route("/e/<exp>/")
    def overview(exp):
        """One experiment's subjects. ?open=<subject> opens that one's row."""
        experiment = _get_available_experiment(exp)
        return render_template(
            "overview.html",
            experiment=experiment.name,
            experiments=[_experiment_row(experiment)],
            open_subject=request.args.get("open"),
        )

    @app.route("/e/<exp>/<subject>/open-folder", methods=["POST"])
    def open_folder(exp, subject):
        """Opens the subject's folder in Finder using `open`
        (this is macOS only for now; Linux/Windows equivalents to be
        added when we are in a position to test them)."""
        experiment = _get_available_experiment(exp)
        # Matched against the listing rather than joined onto the path, so
        # a value like ".." can't reach outside rawdata/.
        path = next(
            (s.path for s in list_subjects(experiment.path) if s.name == subject), None
        )
        if path is None:
            abort(404)
        subprocess.run(["open", str(path)])
        return Response(status=204)

    # Every route below operates on one stack, addressed by the
    # same five URL segments - grouped under one Blueprint so that
    # shared prefix is written once instead of once per route.
    stack_bp = Blueprint(
        "stack",
        __name__,
        url_prefix="/e/<exp>/<subject>/<session>/<datatype>/<zstack:name>",
    )

    @stack_bp.route("/thumb/<channel>.png")
    def thumb(exp, subject, session, datatype, name, channel):
        _, stack = _get_stack(exp, subject, session, datatype, name)

        channels = stack.channels()
        if channel not in channels:
            abort(404)

        try:
            info = stack_info(channels[channel])
            png = slice_png(channels[channel], info.n_slices // 2)
        except UnsupportedStack as e:
            return Response(str(e), status=422, mimetype="text/plain")

        return Response(png, mimetype="image/png")

    @stack_bp.route("/")
    def review(exp, subject, session, datatype, name):
        experiment, stack = _get_stack(
            exp, subject, session, datatype, name
        )
        review_url = image_url(exp, stack.key)

        channel_info = []
        max_slices = 0
        for channel_name, path in stack.channels().items():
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
        if (metadata_path := stack.metadata_path()) is not None:
            try:
                metadata = read_stack_metadata(metadata_path)
            except MetadataError as e:
                metadata_problem = str(e)

        plot_svg, slice_table_problem = None, "no slice table found"
        if (slice_table_path := stack.slice_table_path()) is not None:
            try:
                plot_svg = registration_plot(
                    read_slice_table(slice_table_path),
                    frames_per_slice=metadata.frames_per_slice if metadata else None,
                )
            except MetadataError as e:
                slice_table_problem = str(e)

        sidecars_html = [_render_sidecar(p) for p in stack.sidecars()]

        log_path = stack.log_path()
        commit = result = log_text = None
        if log_path is not None:
            full_text = read_log(log_path)
            commit, result = find_commit(full_text), find_result(full_text)
            log_text = trim_log(full_text)
        # A newer run that failed (or never finished) may have left an older
        # run's outputs, or incomplete ones, so the rest of the page may not
        # match this log.
        latest_run_failed = log_path is not None and run_failed(result)

        return render_template(
            "review.html",
            stack=stack,
            run_label=_run_label(stack),
            review_url=review_url,
            open_folder_url=open_folder_url(exp, stack.subject),
            nav=_review_nav(experiment, stack),
            channel_info=channel_info,
            max_slices=max_slices,
            sidecars_html=sidecars_html,
            metadata=metadata,
            metadata_problem=metadata_problem,
            plot_svg=plot_svg,
            slice_table_problem=slice_table_problem,
            commit=commit,
            result=result,
            run_failed=latest_run_failed,
            log_text=log_text,
            qc=_qc_form(review_url, stack.qc_path()),
            verdicts=VERDICTS,
            status=status(stack),
        )

    @stack_bp.route("/slice/<channel>/<int:index>.png")
    def slice_image(exp, subject, session, datatype, name, channel, index):
        _, stack = _get_stack(exp, subject, session, datatype, name)

        channels = stack.channels()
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

    @stack_bp.route("/contrast/<channel>/<int:index>.json")
    def slice_contrast(exp, subject, session, datatype, name, channel, index):
        """What auto mode would pick for one slice - used to seed manual
        mode's starting min/max when the user switches a channel to it."""
        _, stack = _get_stack(exp, subject, session, datatype, name)

        channels = stack.channels()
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

    @stack_bp.route("/qc", methods=["POST"])
    def save_qc(exp, subject, session, datatype, name):
        _, stack = _get_stack(exp, subject, session, datatype, name)
        return _save_qc(stack.qc_path(), image_url(exp, stack.key))

    app.register_blueprint(stack_bp)

    hcr_bp = Blueprint(
        "hcr",
        __name__,
        url_prefix="/e/<exp>/<subject>/<session>/<datatype>/<hcr:name>",
    )

    def _get_hcr(exp, subject, session, datatype, name):
        experiment = _get_available_experiment(exp)
        images = find_hcr(experiment.path, ImageKey(subject, session, datatype, name))
        if images is None:
            abort(404)
        return experiment, images

    @hcr_bp.route("/")
    def review(exp, subject, session, datatype, name):
        experiment, images = _get_hcr(exp, subject, session, datatype, name)
        review_url = image_url(exp, images.key)
        return render_template(
            "hcr.html",
            images=images,
            nav=_review_nav(experiment, images),
            run_label=_run_label(images),
            open_folder_url=open_folder_url(exp, images.subject),
            status=record_status(images.qc_path()),
            files=[
                HcrFile(name=str(f.relative_to(images.path)), size=f.stat().st_size)
                for f in images.images()
            ],
            qc=_qc_form(review_url, images.qc_path()),
            verdicts=VERDICTS,
        )

    @hcr_bp.route("/qc", methods=["POST"])
    def save_qc(exp, subject, session, datatype, name):
        _, images = _get_hcr(exp, subject, session, datatype, name)
        return _save_qc(images.qc_path(), image_url(exp, images.key))

    app.register_blueprint(hcr_bp)

    return app
