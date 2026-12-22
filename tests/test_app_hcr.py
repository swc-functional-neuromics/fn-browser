import json
import re

import pytest

from tests.conftest import REVIEW_URL

HCR_DIR = "rawdata/sub-001_id-A/ses-002/anat"
HCR_URL = "/e/exp/sub-001_id-A/ses-002/anat/sub-001_ses-002_data-hcr/"
HCR_QC = "sub-001_ses-002_data-qc.json"


@pytest.fixture
def hcr_dir(experiment_root):
    folder = experiment_root / HCR_DIR
    originals = folder / "sub-001_ses-002_data-hcr_software-niselements"
    originals.mkdir(parents=True)
    (originals / "4x_overview.nd2").write_bytes(b"x" * 3000)
    (folder / "sub-001_ses-002_data-hcr_objective-4x.h5").write_bytes(b"x" * 2000)
    return folder


def _subject(html: str, name: str) -> str:
    blocks = html.split('<details class="subject">')[1:]
    return next(b for b in blocks if f'<span class="subject-name">{name}</span>' in b)


def test_overview_shows_hcr(client, hcr_dir):
    (hcr_dir / HCR_QC).write_text(json.dumps({"verdict": "bad", "notes": "4x is blurred"}))
    (hcr_dir / "protocol.pdf").write_bytes(b"x")

    html = client.get("/e/exp/").get_data(as_text=True)

    sub_001 = _subject(html, "sub-001_id-A")
    summary = sub_001.split("</summary>")[0]
    # The stack and the HCR set each keep their own status.
    assert ">unreviewed<" in summary and ">bad<" in summary
    assert f'href="{HCR_URL}"' in summary
    assert "2 files, 5.0 kB" in sub_001
    # Each column names the session its data came from.
    zstack, hcr = summary.split("</a>")[:2]
    assert "ses-001" in zstack and "ses-002" in hcr
    headings = [" ".join(h.split()) for h in re.findall(r"<h2>(.*?)</h2>", sub_001, re.S)]
    assert headings == ["ses-001 &middot; In-vivo z-stack", "ses-002 &middot; Ex-vivo HCR"]
    assert "4x is blurred" in sub_001
    assert "1 other file," in sub_001
    assert HCR_URL not in _subject(html, "sub-002_id-B")


def test_hcr_page_lists_files(client, hcr_dir):
    response = client.get(HCR_URL)

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "sub-001_ses-002_data-hcr_software-niselements/4x_overview.nd2" in html
    assert "sub-001_ses-002_data-hcr_objective-4x.h5" in html
    assert "3.0 kB" in html
    assert "<h1>ses-002 &middot; Ex-vivo HCR</h1>" in html
    assert ">rawdata/sub-001_id-A/ses-002/anat/<" in html


def test_hcr_page_unknown_404(client, hcr_dir):
    assert client.get(HCR_URL.replace("ses-002/", "ses-001/")).status_code == 404
    assert client.get("/e/exp/sub-001_id-A/ses-002/anat/other/").status_code == 404


def test_hcr_save_qc(client, hcr_dir):
    response = client.post(HCR_URL + "qc", data={"verdict": "good", "notes": "fine"})

    assert response.status_code == 303
    assert response.headers["Location"].endswith(HCR_URL)
    record = json.loads((hcr_dir / HCR_QC).read_text())
    assert (record["verdict"], record["notes"]) == ("good", "fine")
    html = client.get(HCR_URL).get_data(as_text=True)
    assert '<span class="badge badge-good">good</span>' in html
    assert ">fine</textarea>" in html


def test_hcr_page_warns_of_unreadable_qc(client, hcr_dir):
    (hcr_dir / HCR_QC).write_text("{not json")

    html = client.get(HCR_URL).get_data(as_text=True)

    assert "qc-unreadable" in html
    assert "The QC record is unreadable" in html


def test_hcr_page_opens_the_subject_folder(client, experiment_root, hcr_dir, monkeypatch):
    calls = []
    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: calls.append(args))
    html = client.get(HCR_URL).get_data(as_text=True)
    action = html.split('<form method="post" action="')[1].split('"')[0]

    assert client.post(action).status_code == 204
    assert calls == [(["open", str(experiment_root / "rawdata/sub-001_id-A")],)]


def test_review_pages_link_the_same_subjects_other_data(client, hcr_dir):
    related = r'<div class="related">.*?<a href="([^"]+)">([^<]+)</a>'

    html = client.get(REVIEW_URL).get_data(as_text=True)
    assert re.search(related, html, re.S).groups() == (HCR_URL, "ses-002 &middot; Ex-vivo HCR")
    html = client.get(HCR_URL).get_data(as_text=True)
    assert re.search(related, html, re.S).groups() == (REVIEW_URL, "ses-001 &middot; In-vivo z-stack")
    # The other subjects' stacks aren't this subject's.
    assert "sub-002" not in html


def test_hcr_prev_next_are_other_hcr_sets(client, experiment_root, hcr_dir):
    folder = experiment_root / "rawdata/sub-003_id-C/ses-002/anat"
    folder.mkdir(parents=True)
    (folder / "sub-003_ses-002_data-hcr_objective-4x.h5").write_bytes(b"x")

    html = client.get(HCR_URL).get_data(as_text=True)

    links = html.split('<div class="prev-next">')[1].split("</div>")[0]
    assert "sub-003_id-C &rsaquo;</a>" in links
    assert "/e/exp/sub-003_id-C/ses-002/anat/sub-003_ses-002_data-hcr/" in links
    assert "sub-002" not in links
