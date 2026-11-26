import json
from types import SimpleNamespace

from PIL import Image

from scripts import run_canvas27_cpu as runner


def test_flux_only_watch_reads_canonical_timing_when_api_omits_it(monkeypatch, tmp_path):
    (tmp_path / "job_id.json").write_text(json.dumps({"id": "flux-retry"}))
    (tmp_path / "submission.json").write_text(json.dumps({
        "pipelines": [{"pipeline": "flux_3_klein_base"}],
    }))
    entries = []
    samples = []
    for index in range(27):
        sample_id = f"case-{index}"
        folder = tmp_path / sample_id
        folder.mkdir()
        image = folder / "generated.png"
        Image.new("RGB", (64, 64)).save(image)
        (folder / "result.json").write_text(json.dumps({"generation_duration_seconds": 12.5}))
        entries.append({"pipeline": "flux_3_klein_base", "sample_id": sample_id,
                        "images": [str(image)], "output_dir": str(folder)})
        samples.append(SimpleNamespace(id=sample_id))
    monkeypatch.setattr(runner, "cohort", lambda: samples)
    monkeypatch.setattr(runner, "api", lambda *args: {
        "status": "completed", "completed": 27, "total": 27, "failed": 0, "results": entries,
    })
    runner.watch("unused", tmp_path)
    summary = json.loads((tmp_path / "summary.json").read_text())
    assert summary["counts"] == {"flux_3_klein_base": 27}
    assert summary["models"]["flux_3_klein_base"]["mean_generation_seconds"] == 12.5
