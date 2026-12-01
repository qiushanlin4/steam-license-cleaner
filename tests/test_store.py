from slc.store import ROW, REMOVE_LINK, TOTAL, _clean

PAGE = """
<table class="account_table">
<tr>
	<td class="license_date_col">4 Mar, 2024</td>
	<td>
		<div class="free_license_remove_link"><a href="javascript:RemoveFreeLicense( 1522371, 'QnVyZ2xpbicBHbm9tZXMgRGVtbw==' );">Remove</a></div>
		Burglin' Gnomes Demo
	</td>
	<td class="license_acquisition_col">Complimentary</td>
</tr>
<tr>
	<td class="license_date_col">1 Jan, 2020</td>
	<td>
		Counter-Strike 2
	</td>
	<td class="license_acquisition_col">Retail</td>
</tr>
</table>
<div>Showing rows 1 - 2 of 1,234 licenses</div>
"""


def test_row_regex_captures_both_rows():
    rows = ROW.findall(PAGE)
    assert len(rows) == 2


def test_remove_link_extracted():
    rows = ROW.findall(PAGE)
    m = REMOVE_LINK.search(rows[0][1])
    assert m and int(m.group(1)) == 1522371
    assert REMOVE_LINK.search(rows[1][1]) is None


def test_clean_name_strips_remove_link():
    rows = ROW.findall(PAGE)
    assert _clean(rows[0][1]) == "Burglin' Gnomes Demo"
    assert _clean(rows[1][1]) == "Counter-Strike 2"


def test_total_regex_both_formats():
    for page, expected in (
        ("Showing licenses 1-100 of 1962", 1962),
        ("Showing rows 1 - 2 of 1,234 licenses", 1234),
        ("正在显示第 1 - 100 个许可（共 5,722 个）", 5722),
    ):
        m = TOTAL.search(page)
        assert m, page
        value = next((g for g in m.groups() if g), None)
        assert int(value.replace(",", "")) == expected, page
