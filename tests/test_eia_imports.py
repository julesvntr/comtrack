import eia_imports


def test_parse_sheets_maps_countries_and_skips_aggregates():
    rows = [
        ["Sourcekey", "MCRIMUS1", "MCRIMUSCA2", "MCRIMUSSA2", "X"],
        ["Date", "U.S. Imports from All Countries of Crude Oil (Thousand Barrels per Day)",
         "U.S. Imports from Canada of Crude Oil (Thousand Barrels per Day)",
         "U.S. Imports from Saudi Arabia of Crude Oil (Thousand Barrels per Day)",
         "U.S. Imports from Atlantis of Crude Oil (Thousand Barrels per Day)"],
        [43466.0, 6000.0, 3700.0, 900.0, 1.0],   # 2019-01-01
        [43101.0, 6000.0, 3500.0, 800.0, 1.0],   # 2018-01-01, before FIRST
        [43497.0, 6100.0, 3800.0, "", 1.0],
    ]
    data, unknown = eia_imports.parse_sheets([rows])
    assert data == {("2019-01", "CAN"): 3700.0, ("2019-01", "SAU"): 900.0, ("2019-02", "CAN"): 3800.0}
    assert unknown == ["Atlantis"]
