import io
import zipfile

import fed_h10

XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<message:MessageGroup xmlns:message="http://www.SDMX.org/resources/SDMXML/schemas/v1_0/message"
  xmlns:frb="http://www.federalreserve.gov/structure/compact/common" xmlns:kf="http://www.federalreserve.gov/structure/compact/H10_H10">
 <frb:DataSet>
  <kf:Series FREQ="9" FX="MAJ" SERIES_NAME="JRXWTFN_N.B"><frb:Obs OBS_STATUS="A" OBS_VALUE="117.4" TIME_PERIOD="2026-12-04" /></kf:Series>
  <kf:Series FREQ="9" FX="BRD" SERIES_NAME="JRXWTFB_N.B">
   <frb:Obs OBS_STATUS="A" OBS_VALUE="123.9881" TIME_PERIOD="2026-11-27" />
   <frb:Obs OBS_STATUS="ND" OBS_VALUE="-9999" TIME_PERIOD="2026-11-26" />
   <frb:Obs OBS_STATUS="A" OBS_VALUE="124.5892" TIME_PERIOD="2026-12-04" />
  </kf:Series>
 </frb:DataSet>
</message:MessageGroup>"""


def test_parse_xml_reads_the_broad_index_and_skips_no_data():
    assert fed_h10.parse_xml(XML, "JRXWTFB_N.B") == [("2026-11-27", 123.9881), ("2026-12-04", 124.5892)]


def test_read_zip_returns_the_data_file():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("H10_struct.xml", b"<x/>")
        z.writestr("H10_data.xml", XML)
    assert fed_h10.read_zip(buf.getvalue()) == XML


def test_weekly_mean_friday_weeks():
    pts = [("2026-11-30", 1.0), ("2026-12-04", 3.0), ("2026-12-07", 10.0)]
    assert fed_h10.weekly_mean(pts) == [("2026-12-04", 2.0), ("2026-12-11", 10.0)]


def test_build_keeps_previous_on_failure():
    def boom():
        raise RuntimeError("down")
    prev = {"usd_broad": {"points": [["2026-12-04", 124.45]]}}
    s = fed_h10.build(fed_h10.SERIES, xml_getter=boom, previous=prev)["series"][0]
    assert s["points"] == [["2026-12-04", 124.45]] and "error" in s


def test_build_flags_a_short_series():
    s = fed_h10.build(fed_h10.SERIES, xml_getter=lambda: XML)["series"][0]
    assert "error" in s  # two weeks only: the file is kept rather than truncated
