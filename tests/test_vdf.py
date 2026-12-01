from slc import vdf

CONFIG = '''
"InstallConfigStore"
{
	"Software"
	{
		"Valve"
		{
			"Steam"
			{
				"AccountName"		"tester"
				"BetaKey"		""
			}
		}
	}
}
'''

LOGINUSERS = '''
"users"
{
	"76561199004272328"
	{
		"AccountName"		"tester"
		"PersonaName"		"Someone"
		"RememberPassword"		"1"
		"MostRecent"		"1"
		"AutoLogin"		"1"
	}
	"76561199225644916"
	{
		"AccountName"		"alt"
		"PersonaName"		"Alt"
		"RememberPassword"		"0"
		"AutoLogin"		"0"
	}
}
'''

LOCALCONFIG = '''
"UserLocalConfigStore"
{
	"Software"
	{
		"Valve"
		{
			"Steam"
			{
				"apps"
				{
					"440"
					{
						"LastPlayed"		"1700000000"
						"Playtime"		"1234"
					}
					"730"
					{
						"Playtime"		"7"
					}
					"999"
					{
						"LastPlayed"		"1600000000"
					}
				}
			}
		}
	}
}
'''


def test_loads_nested(tmp_path):
    p = tmp_path / "config.vdf"
    p.write_text(CONFIG, encoding="utf-8")
    data = vdf.load(p)
    node = data["InstallConfigStore"]["Software"]["Valve"]["Steam"]
    assert node["AccountName"] == "tester"
    assert node["BetaKey"] == ""


def test_login_users(tmp_path):
    steam = tmp_path / "steam"
    (steam / "config").mkdir(parents=True)
    (steam / "config" / "loginusers.vdf").write_text(LOGINUSERS, encoding="utf-8")
    users = vdf.login_users(steam)
    assert set(users) == {"tester", "alt"}
    assert users["tester"]["steamid64"] == "76561199004272328"
    assert users["tester"]["auto_login"] is True
    assert users["alt"]["auto_login"] is False


def test_playtime(tmp_path):
    steam = tmp_path / "steam"
    d = steam / "userdata" / "1044006600" / "config"
    d.mkdir(parents=True)
    (d / "localconfig.vdf").write_text(LOCALCONFIG, encoding="utf-8")
    table = vdf.playtime_for_user(steam, "1044006600")
    assert table[440] == 1234
    assert table[730] == 7
    assert 999 not in table


def test_accountid3_conversion():
    assert vdf.steamid64_to_accountid3("76561199004272328") == "1044006600"


def test_dumps_roundtrip():
    obj = {"a": {"b": "1"}, "c": "2"}
    assert vdf.loads(vdf.dumps(obj)) == obj
