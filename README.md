# steam-license-cleaner

Bulk-remove the free Steam licenses you never played — the demos, the
"free weekend" packages, the giveaways that piled up in your library over the
years — without clicking *Remove* a thousand times.

It reads your real license list, cross-references your real playtime, and then
deletes only the packages you never touched, using whichever channel Steam
actually honours.

```
$ slc scan
  pages=20  total=1962  removable=1801
  playtime entries: 301
  verdict: delete=1794, keep=7

$ slc delete
OK   1522371  Burglin' Gnomes Demo
OK   1472541  BidKing Demo
...
```

Ship it as one file:

```bash
pyinstaller --clean --noconfirm slc.spec     # -> dist/slc.exe, 8.5 MB
```

---

## Why this exists

Steam has no bulk licence manager. The account page gives you one `Remove`
link per row, and that endpoint is throttled to roughly **one successful
removal per eleven minutes per account** — and every rejected attempt inside
the cooldown makes the next slot arrive later. Cleaning a few thousand packages
that way takes weeks and babysitting.

There is a second, much faster path: the desktop client can cancel a licence
over its own connection to Steam's CM servers, and that path is not throttled
the same way. `steam-license-cleaner` uses it first, then falls back to the web
endpoint for whatever is left.

| channel | how | speed | what it can remove |
| --- | --- | --- | --- |
| **client** | `UserAccount.CancelLicenseForApp#1` from inside `steamwebhelper` | ~7–13 removals/sec | licences Steam marks **Active** |
| **web** | `POST /account/removelicense` | ~1 per 11 min | any package with a `Remove` link |

---

## Install

### Prebuilt binary (no Python needed)

Download `slc.exe` from the [releases page](../../releases) and run it.

### From source

```bash
git clone https://github.com/<you>/steam-license-cleaner
cd steam-license-cleaner
pip install .
```

Python 3.9+ and `websocket-client` (installed automatically).

### Build the single-file executable yourself

```bash
pip install ".[build]"
pyinstaller --clean --noconfirm slc.spec
# -> dist/slc.exe
```

---

## Use

### 1. Start Steam with the debug port open

The fast channel drives the running client, so the client has to expose its
DevTools port. Close Steam completely, then:

```bat
"C:\Program Files (x86)\Steam\steam.exe" -cef-enable-debugging
```

Log in as usual. Verify:

```bash
slc doctor
```

```
  client channel  ready
  licenses_print  Active=147, Inactive=479
  web channel     ready
```

Without `-cef-enable-debugging` everything still works, but only through the
slow web channel.

### 2. Pull a store session

```bash
slc cookies --out cookies.json
```

This copies the cookies the client already has. You can also export them from
your browser as a JSON list of `{name, value, domain, path}`.

### 3. Scan — nothing is deleted yet

```bash
slc scan --cookies cookies.json
```

Writes `scan.json` and `scan.csv` (in `~/.slc` by default):

| package_id | name | acquired | source | license_state | app_ids | verdict |
| --- | --- | --- | --- | --- | --- | --- |
| 401407 | Apex Legends | 1 Dec, 2026 | Complimentary | Active | 1172470 | keep |
| 1522371 | Burglin' Gnomes Demo | 4 Mar, 2024 | Complimentary | Inactive | 4356080 | delete |

A package is marked `delete` only when the store offers a remove link **and**
there is no recorded playtime for any app it grants. Read the CSV before you
continue — it is the entire decision, in full.

### 4. Delete

```bash
slc delete --cookies cookies.json --dry-run   # show the plan
slc delete --cookies cookies.json             # do it
```

Progress is checkpointed in `~/.slc/state.json`, so an interrupted run resumes
where it stopped. Every real removal is appended to `~/.slc/removed.jsonl`.

Useful flags:

- `--max-rounds 0` (default) — client channel only, skip the slow web loop
- `--max-rounds 20` — at most twenty web attempts, then exit
- `--max-rounds -1` — keep looping the web channel until nothing is left
- `--max-misses 3` — stop retrying a package after three web refusals
- `slc monitor` — live dashboard
- `slc status` — one-shot summary

---

## What it will not do

Read this before opening an issue about "it says it removed 400 but they are
still there".

A licence Steam reports as **Inactive** — or one that does not appear in the
client's licence table at all — cannot be removed by any channel. Tested and
exhausted:

- `POST /account/removelicense` returns `84` (`RateLimitExceeded`) forever
- the support wizard's `AjaxDoPackageRemove` returns a generic failure
- `CancelLicenseForApp` returns `8` / `29` and the package stays in the list
- `success: 29` from the web endpoint means *duplicate request*, **not**
  "already gone" — always verify on the account page
- there is no package-level removal service anywhere in the client binary
  (the only licence service is `UserAccount.CancelLicenseForApp#1`)

In a test account with ~5.7k packages, ~65% were removable and the remaining
~35% were all Inactive/untracked. That ceiling is Steam's, not the tool's.

It also will not touch anything with recorded playtime. Ever.

---

## How it works

```
                 ┌──────────────────────────┐
  licenses page ─┤ store.py   (HTML scan)   ├─ package id + name
                 └──────────────────────────┘
                 ┌──────────────────────────┐
 client console ─┤ licenses.py (parse)      ├─ package -> app ids, Active/Inactive
                 └──────────────────────────┘
                 ┌──────────────────────────┐
  localconfig ───┤ vdf.py / profile.py      ├─ app id -> minutes played
                 └──────────────────────────┘
                              │
                    profile.build_candidates
                              │
              ┌───────────────┴───────────────┐
      client channel                    web channel
   CancelLicenseForApp               POST removelicense
   (fast, Active only)               (slow, any package)
```

The client channel works by evaluating JavaScript inside the client's own
`SharedJSContext` target over CDP. The two webpack modules it needs are located
**by capability**, not by hard-coded id, so a Steam update that renumbers them
does not break the tool:

```js
var svc = req(serviceModule);   // exposes Kr + wf.CancelLicenseForApp
var proto = req(protoModule);   // exposes w.Init
var q = proto.w.Init(svc.Kr);
q.Body().set_appid(appid);
await svc.wf.CancelLicenseForApp(window.cm.GetServiceTransport(), q);
```

---

## Safety

- `slc scan` deletes nothing.
- `slc delete --dry-run` deletes nothing.
- Deletion is permanent and there is no undo. Removed free packages can usually
  be re-added from the store page, but nothing here restores them for you.
- Credentials stay local. `cookies.json` contains a live session — treat it like
  a password, and it is gitignored for a reason.

---

## 中文说明

批量清理 Steam 库里**从没玩过**的免费游戏许可（试玩版、免费周末、各种喜加一）。

```bash
# 1. 关掉 Steam，用调试端口重启
"C:\Program Files (x86)\Steam\steam.exe" -cef-enable-debugging

# 2. 检查环境
slc doctor

# 3. 导出商店会话
slc cookies --out cookies.json

# 4. 扫描（只生成清单，不删任何东西）
slc scan --cookies cookies.json

# 5. 先看计划，再执行
slc delete --cookies cookies.json --dry-run
slc delete --cookies cookies.json
```

判定规则只有一条：**商店页有「移除」链接，且该许可对应的 app 游玩时间为 0**。
清单会写成 CSV，删之前请自己过一遍。

客户端通道（快，每秒 7–13 个）只能用 `CancelLicenseForApp`，只对 Steam 标记为
`Active` 的许可有效；剩下的一律走网页通道（慢，约 11 分钟 1 个）。状态为
`Inactive` 或不在客户端许可表里的包，三条通道都删不掉——这是 Steam 的限制。

---

## License

MIT — see [LICENSE](LICENSE).
