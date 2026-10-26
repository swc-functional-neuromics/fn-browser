from collections import Counter
from pathlib import Path
from urllib.parse import quote

from flask import Flask, Response, abort, current_app, redirect, render_template, request

from brain_browser.config import load_config
from brain_browser.imaging import UnsupportedStack, slice_png, stack_info
from brain_browser.layout import Derivative, find_derivative, list_derivatives
from brain_browser.logs import find_commit_hash
from brain_browser.qc import QCReadError, read_qc, status


def derivative_url(exp: str, d: Derivative) -> str:
    """The URL this app links to for one derivative's own review page.
    No route matches this path yet - it's defined here first so the
    overview can link to it, and so that whatever route eventually
    handles it can register against this exact same pattern."""
    segments = (exp, d.subject, d.session, d.datatype, d.name)
    return "/e/" + "/".join(quote(s, safe="") for s in segments) + "/"


def create_app(config_path: Path) -> Flask:
    app = Flask(__name__)
    app.config["EXPERIMENTS"] = {e.name: e for e in load_config(config_path)}

    @app.context_processor
    def inject_experiments():
        return {"experiments": current_app.config["EXPERIMENTS"].values()}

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

            commit_hash = None
            log_path = d.log_path()
            if log_path is not None:
                # Search the full log, not read_log's truncated display
                # text - the hash is usually near the top of the log,
                # which read_log's "last max_lines" truncation would
                # otherwise cut away on a long log.
                full_text = log_path.read_bytes().decode(errors="replace")
                commit_hash = find_commit_hash(full_text)

            channels = d.channels()
            first_channel = next(iter(channels), None)
            url = derivative_url(exp, d)

            rows.append(
                {
                    "derivative": d,
                    "url": url,
                    "status": d_status,
                    "notes": notes[:80],
                    "commit_hash": commit_hash[:7] if commit_hash else None,
                    "thumb_url": (
                        f"{url}thumb/{quote(first_channel, safe='')}.png"
                        if first_channel
                        else None
                    ),
                }
            )

        return render_template(
            "overview.html",
            exp=exp,
            view=view,
            rows=rows,
            status_counts=status_counts,
        )

    @app.route(
        "/e/<exp>/<subject>/<session>/<datatype>/<name>/thumb/<channel>.png"
    )
    def thumb(exp, subject, session, datatype, name, channel):
        experiment = _get_available_experiment(exp)

        derivative = find_derivative(
            experiment.path, subject, session, datatype, name
        )
        if derivative is None:
            abort(404)

        channels = derivative.channels()
        if channel not in channels:
            abort(404)

        try:
            info = stack_info(channels[channel])
            png = slice_png(channels[channel], info.n_slices // 2)
        except UnsupportedStack:
            abort(422)

        return Response(png, mimetype="image/png")

    def _get_available_experiment(exp):
        experiment = current_app.config["EXPERIMENTS"].get(exp)
        if experiment is None or not experiment.available:
            abort(404)
        return experiment

    return app
