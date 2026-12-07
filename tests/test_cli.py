from typer.testing import CliRunner

from friction import cli
from friction.discovery.places import Page, PlaceResult

runner = CliRunner()


def _env(monkeypatch, tmp_path, key="KEY"):
    monkeypatch.chdir(tmp_path)  # keep away from a real .env
    monkeypatch.setenv("COLUMNS", "200")
    monkeypatch.setenv("FRICTION_DB", str(tmp_path / "cli.db"))
    if key is None:
        monkeypatch.delenv("GOOGLE_PLACES_API_KEY", raising=False)
    else:
        monkeypatch.setenv("GOOGLE_PLACES_API_KEY", key)


def test_missing_key_exits_2(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path, key=None)
    result = runner.invoke(cli.app, ["discover", "clinic", "-l", "Dar es Salaam"])
    assert result.exit_code == 2
    assert "GOOGLE_PLACES_API_KEY" in result.output


def test_discover_then_leads(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)

    def fake_iter_pages(self, keyword, location, *, limit, region):
        yield Page(results=[
            PlaceResult(place_id="A", name="Small Clinic", review_count=3),
            PlaceResult(place_id="B", name="Big Clinic", review_count=900, website="https://b.x"),
            PlaceResult(place_id="C", name="Closed Clinic", review_count=50,
                        business_status="CLOSED_PERMANENTLY"),
        ], invalid=1)

    monkeypatch.setattr(cli.PlacesClient, "iter_pages", fake_iter_pages)
    result = runner.invoke(cli.app, ["discover", "clinic", "-l", "Dar es Salaam", "-n", "5"])
    assert result.exit_code == 0, result.output
    assert "found=3 new=3 updated=0 skipped=1" in result.output

    result = runner.invoke(cli.app, ["leads"])
    assert result.exit_code == 0
    assert result.output.index("Big Clinic") < result.output.index("Small Clinic")
    assert "Closed Clinic" not in result.output
    assert "Closed Clinic" in runner.invoke(cli.app, ["leads", "--all"]).output

    result = runner.invoke(cli.app, ["runs"])
    assert "success" in result.output
