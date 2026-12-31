import csv
import io
import zipfile

import baci


def _zip(tmp_path):
    p = tmp_path / "baci.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("country_codes_V202601.csv", "country_code,country_name,country_iso2,country_iso3\n682,Saudi Arabia,SA,SAU\n699,India,IN,IND\n490,Other Asia nes,,\n")
        z.writestr("BACI_HS17_Y2018_V202601.csv", "t,i,j,k,v,q\n2018,682,699,270900,10.0,5.0\n")
        z.writestr("BACI_HS17_Y2019_V202601.csv",
                   "t,i,j,k,v,q\n2019,682,699,270900,  1500.5,  3000.25\n2019,682,490,270900,20.0,         NA\n2019,682,699,271019,99.0,99.0\n")
    return p


def test_latest_version_picks_highest():
    html = '<a href="x/BACI_HS17_V202501.zip">a</a> <a href="x/BACI_HS17_V202601.zip">b</a> BACI_HS92_V202701.zip'
    assert baci.latest_version(html) == "202601"
    assert baci.latest_version("nothing") is None


def _refused(url):
    raise OSError("HTTP Error 403: Forbidden")


def test_unreadable_page_never_goes_back_to_an_older_version(capsys):
    assert baci.published_version("202701", get=_refused) == "202701"
    assert baci.published_version(None, get=_refused) == baci.FALLBACK_VERSION
    assert baci.published_version("202701", get=lambda url: b"no link") == "202701"
    assert capsys.readouterr().out.count("::warning") == 3


def test_new_version_is_picked_up_without_a_warning(capsys):
    assert baci.published_version("202601", get=lambda url: b"BACI_HS17_V202701.zip") == "202701"
    assert capsys.readouterr().out == ""


def test_num_handles_padding_and_na():
    assert baci.num("   12.5") == 12.5
    assert baci.num("        NA") is None
    assert baci.num("") is None


def test_extract_keeps_crude_from_first_year(tmp_path):
    rows, countries = baci.extract(_zip(tmp_path), first_year=2019)
    assert rows == [(2019, "SAU", "IND", 1500.5, 3000.25), (2019, "SAU", "X490", 20.0, None)]
    assert countries == {"IND": "India", "SAU": "Saudi Arabia", "X490": "Other Asia nes"}


def test_write_round_trip(tmp_path):
    out = tmp_path / "t.csv"
    baci.write([(2019, "SAU", "IND", 1500.5, None)], out)
    rows = list(csv.DictReader(io.StringIO(out.read_text())))
    assert rows == [{"year": "2019", "exporter": "SAU", "importer": "IND", "value_kusd": "1500.500", "tonnes": ""}]
