"""Facebook Reels Scraper + Transcripts.
Reel URLs or page/handle listing -> metadata; native FB captions first, then local Whisper with a no-speech filter.
Never logs proxy URLs or credentials."""
from __future__ import annotations
import asyncio, os, time
from apify import Actor
from . import fbreels as fb
from . import failsafe


def _cpus():
    from .transcribe import eff_cpus
    return eff_cpus()

EV_REEL = "reel"                    # one reel row with metadata (+ native-caption transcript when available)
EV_WHISPER = "whisper-transcript"   # add-on: one reel transcribed by Whisper (status ok)
HALT_STATUSES = ("ok",)
MIN_WHISPER_MB = 2048               # below this Whisper is skipped (free) instead of risking OOM / very slow runs


def mem_mb() -> int:
    try:
        return int(os.environ.get("ACTOR_MEMORY_MBYTES") or os.environ.get("APIFY_MEMORY_MBYTES") or 0)
    except ValueError:
        return 0


def can_charge(event: str, n: int = 1) -> bool:
    try:
        left = Actor.get_charging_manager().calculate_max_event_charge_count_within_limit(event)
    except Exception:
        return True
    return left is None or left >= n


def to_srt(segs):
    def ts(x):
        ms = int(round(x * 1000)); h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
        return f"{h:02}:{m:02}:{s:02},{ms:03}"
    return "\n".join(f"{i}\n{ts(s['start'])} --> {ts(s['end'])}\n{s['text']}\n" for i, s in enumerate(segs, 1))


class Ctx:
    def __init__(self, inp, proxy_cfg):
        self.inp = inp; self.proxy_cfg = proxy_cfg
        self.mode = inp.get("proxyMode", "auto")
        self.tmode = inp.get("transcriptMode", "auto")
        self.wmodel_requested = str(inp.get("whisperModel") or "base").strip().lower()
        # "small" is deprecated: it is not baked into the image (484 MB cold download) and costs more than it earns.
        # Any request other than "base" runs as "base" and is reported in the log, status message and OUTPUT.
        self.wmodel = "base"
        self.wmodel_mapped = self.wmodel_requested != "base"
        self.wleft = int(inp.get("maxWhisperTranscripts", 50))
        self.wmaxdur = float(inp.get("maxWhisperDurationSecs", 180))
        self.ttimeout = 900  # safety net only (includes waiting for the Whisper lock)
        self.maxpp = max(1, min(int(inp.get("maxReelsPerPage", 20)), 2000))
        self.doc = (inp.get("gqlDocId") or fb.DOC_TAB).strip()
        self.conc = max(1, min(int(inp.get("maxConcurrency", 8)), 16))
        self.sem = asyncio.Semaphore(self.conc)
        self.wsem = asyncio.Semaphore(2)  # bound concurrent audio downloads waiting on Whisper (keeps peak RAM low)
        self.direct_session = fb.new_session(None)
        self.seen = set(); self.stopped = False; self.sess = 0
        self.st = {"reels": 0, "statuses": {}, "transcriptStatus": {}, "transcriptSource": {}, "fetchedVia": {},
                   "pages": {}, "whisper": {"n": 0, "audioSecs": 0.0, "speechSecs": 0.0, "wallSecs": 0.0, "downloadMB": 0.0},
                   "wireMB": 0.0}
        self.tasks = []; self.t0 = time.time(); self.last_status_ts = 0.0
        t_at = Actor.configuration.timeout_at
        # Graceful time budget: past this point no new Whisper jobs or listing pages start; rows still get saved.
        self.deadline = (t_at.timestamp() - max(60.0, min(300.0, (t_at.timestamp() - time.time()) * 0.1))) if t_at else None
        self.budget_hit = False
        m = mem_mb(); self.lowmem = bool(m) and m < MIN_WHISPER_MB and self.tmode in ("auto", "whisper")

    def plan(self, listing=False):
        if self.mode == "none" or not self.proxy_cfg:
            return ["direct", "direct"] if listing else ["direct", "direct", "direct"]
        if self.mode == "proxy":
            return ["proxy", "proxy", "proxy"]
        return ["direct", "direct", "proxy"] if listing else ["direct", "proxy", "proxy"]

    async def session(self, kind):
        if kind == "proxy":
            self.sess += 1
            return fb.new_session(await self.proxy_cfg.new_url(session_id=f"fbr{self.sess % 5000}")), kind
        return fb.new_session(None), kind

    def bump(self, k, v, n=1):
        d = self.st[k]; d[v] = d.get(v, 0) + n


def clean(rec, inp):
    rec = dict(rec); rec.pop("_dash", None)
    rec["captionTracks"] = [{k: v for k, v in t.items() if k != "_url"} for t in rec.get("captionTracks") or []]
    if not inp.get("includeVideoUrls", True):
        rec.pop("videoUrlSd", None); rec.pop("videoUrlHd", None)
    return rec


def _get_media_bytes(ctx: Ctx, S, url, max_secs=60, max_bytes=60_000_000):
    """Fetch signed CDN media (captions/audio) direct first when S uses a proxy in auto mode, falling back to S."""
    if ctx.mode != "proxy" and getattr(S, "proxies", None):
        try:
            return fb.get_bytes(ctx.direct_session, url, max_secs=max_secs, max_bytes=max_bytes)
        except Exception:
            pass
    return fb.get_bytes(S, url, max_secs=max_secs, max_bytes=max_bytes)


def _native_or_preflight(ctx: Ctx, rec, S):
    """Try native FB captions and check Whisper gates. Returns (tf_dict, audio_url_or_None)."""
    out = {"transcript": None, "transcriptSource": None, "transcriptLanguage": None}
    if ctx.tmode == "none":
        out["transcriptStatus"] = "not_requested"; return out, None
    tracks = rec.get("captionTracks") or []
    orig = [t for t in tracks if t["type"] == "original" and t.get("_url")]
    if ctx.tmode in ("auto", "native") and orig:
        try:
            raw = _get_media_bytes(ctx, S, orig[0]["_url"], max_secs=30, max_bytes=3_000_000).decode("utf-8", "replace")
            segs = fb.parse_srt(raw)
            if segs:
                out.update(transcript=" ".join(s["text"] for s in segs), transcriptSource="facebook_captions",
                           transcriptLanguage=orig[0]["locale"], transcriptStatus="ok", _segs=segs)
                return out, None
        except Exception as e:
            out["captionError"] = f"{type(e).__name__}: {str(e)[:80]}"
    if ctx.tmode == "native":
        out["transcriptStatus"] = "no_captions"; return out, None
    dur = rec.get("durationSecs") or 0
    if dur and dur > ctx.wmaxdur:
        out["transcriptStatus"] = "skipped_duration"; return out, None
    if ctx.lowmem:
        out["transcriptStatus"] = "skipped_memory"; return out, None
    au = fb.audio_url(rec.get("_dash"))
    if not au:
        out["transcriptStatus"] = "no_audio"; return out, None
    return out, au


def _whisper_sync(ctx: Ctx, out, S, au):
    """Download audio and run local Whisper. Returns completed transcript dict."""
    try:
        data = _get_media_bytes(ctx, S, au, max_secs=60)
        ctx.st["whisper"]["downloadMB"] += len(data) / 1e6
        from . import transcribe as tr
        w = tr.transcribe(data, ctx.wmodel, ctx.inp.get("transcriptLanguage") or None, deadline=ctx.deadline)
    except Exception as e:
        out.update(transcriptStatus="error", transcriptError=f"{type(e).__name__}: {str(e)[:100]}"); return out
    if w.get("status") == "skipped_time_limit":
        ctx.budget_hit = True
        out["transcriptStatus"] = "skipped_time_limit"; return out
    W = ctx.st["whisper"]; W["n"] += 1
    for k in ("audioSecs", "speechSecs", "wallSecs"):
        W[k] += w.get(k) or 0
    out["transcriptStatus"] = w["status"]
    if w["status"] in ("ok", "low_confidence") and w["segments"]:
        out.update(transcript=" ".join(s["text"] for s in w["segments"]), transcriptSource="whisper",
                   transcriptLanguage=w.get("language"), transcriptLanguageProbability=w.get("languageProbability"),
                   _segs=w["segments"])
    else:
        out["transcriptLanguage"] = None
    return out


async def finish(ctx: Ctx, rec, S, via, extra):
    """Add transcript fields, push and charge one reel."""
    if ctx.stopped:
        return
    if not can_charge(EV_REEL):
        ctx.stopped = True; return
    async with ctx.sem:
        if ctx.stopped:
            return
        try:
            tf, au = await asyncio.wait_for(asyncio.to_thread(_native_or_preflight, ctx, rec, S), timeout=60)
        except asyncio.TimeoutError:
            tf, au = {"transcript": None, "transcriptSource": None, "transcriptLanguage": None,
                      "transcriptStatus": "error", "transcriptError": "caption_timeout"}, None
    if au:
        # Reserve Whisper budget in the event loop (race-free) and run outside ctx.sem so fast reels never stall.
        dur = rec.get("durationSecs") or 0
        if ctx.wleft <= 0 or not can_charge(EV_WHISPER):
            tf["transcriptStatus"] = "skipped_budget"
        elif ctx.deadline:
            W0 = ctx.st["whisper"]; ratio = (W0["wallSecs"] / W0["audioSecs"]) if W0["audioSecs"] > 30 else 0.25
            if time.time() + (dur or 60) * ratio + 5 > ctx.deadline:
                ctx.budget_hit = True
                tf["transcriptStatus"] = "skipped_time_limit"
        if "transcriptStatus" not in tf:
            ctx.wleft -= 1
            async with ctx.wsem:
                try:
                    tf = await asyncio.wait_for(asyncio.to_thread(_whisper_sync, ctx, tf, S, au), timeout=ctx.ttimeout)
                except asyncio.TimeoutError:
                    Actor.log.warning(f"transcript timeout for {rec['reelId']}")
                    tf = {"transcript": None, "transcriptSource": None, "transcriptLanguage": None,
                          "transcriptStatus": "error", "transcriptError": "timeout"}
            if tf.get("transcriptStatus") == "skipped_time_limit":
                ctx.wleft += 1
    if ctx.stopped:
        return
    if not can_charge(EV_REEL):
        ctx.stopped = True; return
    segs = tf.pop("_segs", None)
    row = {**extra, **clean(rec, ctx.inp), "status": "ok", "fetchedVia": via, **tf}
    if segs and ctx.inp.get("includeSegments", True): row["segments"] = segs
    if segs and ctx.inp.get("includeSrt", False): row["srt"] = to_srt(segs)
    cr = await Actor.push_data(row, charged_event_name=EV_REEL)
    if getattr(cr, "event_charge_limit_reached", False):
        ctx.stopped = True
    if row.get("transcriptSource") == "whisper" and row["transcriptStatus"] == "ok":
        try:
            await Actor.charge(EV_WHISPER)
        except Exception:
            pass
    ctx.st["reels"] += 1; ctx.bump("statuses", "ok"); ctx.bump("transcriptStatus", row["transcriptStatus"])
    ctx.bump("transcriptSource", row.get("transcriptSource") or "none"); ctx.bump("fetchedVia", via)
    if ctx.st["reels"] % 10 == 0:
        Actor.log.info(f"{ctx.st['reels']} reels done · whisper {ctx.st['whisper']}")
    now = time.time()
    if ctx.st["reels"] == 1 or ctx.st["reels"] % 5 == 0 or (now - ctx.last_status_ts) >= 15.0:
        ctx.last_status_ts = now
        ts_str = ", ".join(f"{k} {v}" for k, v in ctx.st["transcriptStatus"].items())
        await Actor.set_status_message(f"{ctx.st['reels']} reels · transcripts {ts_str}")


async def status_row(ctx, row):
    ctx.bump("statuses", row["status"])
    await Actor.push_data(row)  # error / status rows are free


async def do_reel(ctx: Ctx, vid, url, inp_url):
    last = None
    for kind in ctx.plan():
        S, via = await ctx.session(kind)
        try:
            code, final, h, w = await asyncio.to_thread(fb.fetch, S, url)
            ctx.st["wireMB"] += w / 1e6
            c = fb.classify(code, final, h, vid)
            if c == "ok":
                recs = fb.extract_reels(fb.json_roots(h)); del h
                rec = recs.get(vid)
                if not rec:
                    last = "parse_failed"; continue
                ctx.tasks.append(asyncio.create_task(finish(ctx, rec, S, via, {"inputUrl": inp_url, "sourcePage": None})))
                return
            if c == "not_found":
                return await status_row(ctx, {"inputUrl": inp_url, "reelId": vid, "url": url, "status": "not_found",
                                              "note": "Reel deleted, private, or not a reel"})
            last = c
        except Exception as e:
            last = f"{type(e).__name__}: {str(e)[:100]}"
        await asyncio.sleep(0.7)
    await status_row(ctx, {"inputUrl": inp_url, "reelId": vid, "url": url, "status": "error", "error": last})


async def do_page(ctx: Ctx, handle, tab_url, inp_url):
    loop = asyncio.get_running_loop(); got = {"n": 0}; last = None; t0 = time.time()
    for kind in ctx.plan(listing=True):
        S, via = await ctx.session(kind)

        def on_batch(batch, S=S, via=via):
            if ctx.deadline and time.time() > ctx.deadline:
                ctx.budget_hit = True
                raise RuntimeError("time budget reached: listing stopped")
            def sched():
                for rec in batch:
                    if rec["reelId"] in ctx.seen: continue
                    ctx.seen.add(rec["reelId"]); got["n"] += 1
                    ctx.tasks.append(asyncio.create_task(finish(ctx, rec, S, via, {"inputUrl": inp_url, "sourcePage": handle})))
            loop.call_soon_threadsafe(sched)
        try:
            r = await asyncio.to_thread(fb.list_page, S, tab_url, ctx.maxpp - got["n"], ctx.doc, None,
                                        90 if kind == "proxy" else 60, 0.4, on_batch)
            await asyncio.sleep(0)
            ctx.st["wireMB"] += r["wireBytes"] / 1e6
            ctx.st["pages"][handle] = {"reels": got["n"], "calls": r["calls"], "via": via, "err": r["err"],
                                       "secs": round(time.time() - t0, 1), "wireMB": round(r["wireBytes"] / 1e6, 1)}
            if got["n"] == 0:
                await status_row(ctx, {"inputUrl": inp_url, "sourcePage": handle, "status": "no_reels",
                                       "note": "No public reels found for this page (or it needs login)", "error": r["err"]})
            return
        except Exception as e:
            last = f"{type(e).__name__}: {str(e)[:100]}"
            if got["n"]:  # partial listing: keep what we have
                ctx.st["pages"][handle] = {"reels": got["n"], "via": via, "err": last, "secs": round(time.time() - t0, 1)}
                return
        await asyncio.sleep(1)
    ctx.st["pages"][handle] = {"reels": 0, "err": last}
    await status_row(ctx, {"inputUrl": inp_url, "sourcePage": handle, "status": "page_error", "error": last})


async def resolve_share(ctx, u):
    try:
        S, _ = await ctx.session("direct")
        r = await asyncio.to_thread(lambda: S.get(u, timeout=(8, 20), allow_redirects=True, stream=True))
        final = r.url; r.close()
        p = fb.parse_input(final)
        return p if p and p[0] != "share" else None
    except Exception:
        return None


async def main():
    async with Actor, failsafe.guard():
        inp = await Actor.get_input() or {}
        raw = list(inp.get("startUrls") or []) + list(inp.get("pages") or [])
        if not raw:
            msg = "No input: add at least one Facebook reel URL, page URL or page handle (startUrls)."
            await Actor.push_data({"status": "invalid_input", "note": msg})
            await Actor.set_status_message(msg, is_terminal=True); return
        proxy_cfg = None
        if inp.get("proxyMode", "auto") != "none":
            try:
                proxy_cfg = await Actor.create_proxy_configuration(actor_proxy_input=inp.get("proxyConfiguration") or {"useApifyProxy": True})
            except Exception as e:
                Actor.log.warning(f"Proxy unavailable, continuing without proxy ({type(e).__name__})")
        ctx = Ctx(inp, proxy_cfg)
        reels, pages, bad = [], [], []
        for item in raw:
            u = item.get("url") if isinstance(item, dict) else item
            p = fb.parse_input(item)
            if p and p[0] == "share":
                p = await resolve_share(ctx, p[2])
            if not p: bad.append(u); continue
            if p[0] == "reel":
                if p[1] in ctx.seen: continue
                ctx.seen.add(p[1]); reels.append((p[1], p[2], u))
            elif p[1] not in [x[0] for x in pages]:
                pages.append((p[1], p[2], u))
        for b in bad:
            await status_row(ctx, {"inputUrl": b, "status": "invalid_input", "error": "Not a recognised Facebook reel/page URL or handle"})
        Actor.log.info(f"{len(reels)} reel URLs, {len(pages)} pages (max {ctx.maxpp}/page), transcriptMode {ctx.tmode}, "
                       f"proxyMode {ctx.mode}, proxy {'on' if proxy_cfg else 'off'}, concurrency {ctx.conc}, cpus {_cpus()}")
        if ctx.wmodel_mapped:
            Actor.log.warning(f"whisperModel '{ctx.wmodel_requested}' requested: 'small' is deprecated; using the 'base' Whisper model instead.")
        if ctx.lowmem:
            Actor.log.warning(f"Run memory {mem_mb()} MB is below {MIN_WHISPER_MB} MB: Whisper transcripts are skipped "
                              "(transcriptStatus = skipped_memory, not charged). Facebook captions still work. Set run memory to 4096 MB for Whisper.")
        elif ctx.tmode in ("auto", "whisper") and mem_mb() and mem_mb() < 4096:
            Actor.log.info("Tip: 4096 MB (1 full vCPU) is the fastest setting for Whisper transcripts.")
        rsem = asyncio.Semaphore(ctx.conc)

        async def lim(coro):
            async with rsem:
                return await coro
        psem = asyncio.Semaphore(max(1, min(int(inp.get("maxPageConcurrency", 2)), 4)))

        async def plim(coro):
            async with psem:
                return await coro
        await asyncio.gather(*[lim(do_reel(ctx, *r)) for r in reels], *[plim(do_page(ctx, *p)) for p in pages])
        while True:  # finish tasks can be scheduled late by listing callbacks
            pend = [t for t in ctx.tasks if not t.done()]
            if not pend: break
            await asyncio.gather(*pend, return_exceptions=True)
        st = ctx.st; W = st["whisper"]
        for k in ("audioSecs", "speechSecs", "wallSecs", "downloadMB"): W[k] = round(W[k], 1)
        st["wireMB"] = round(st["wireMB"], 1); st["runSecs"] = round(time.time() - ctx.t0, 1)
        st["stoppedAtMaxCharge"] = ctx.stopped; st["invalidInputs"] = len(bad); st["cpus"] = _cpus()
        st["whisperModel"] = {"requested": ctx.wmodel_requested, "used": ctx.wmodel, "mappedToBase": ctx.wmodel_mapped}
        await Actor.set_value("OUTPUT", st)
        msg = f"Done: {st['reels']} reels"
        if st["transcriptStatus"]:
            msg += " · transcripts " + ", ".join(f"{k} {v}" for k, v in st["transcriptStatus"].items())
        other = {k: v for k, v in st["statuses"].items() if k != "ok"}
        if other: msg += " · other rows " + ", ".join(f"{k} {v}" for k, v in other.items())
        if ctx.stopped: msg += " · Stopped early: max charge per run reached."
        if st["transcriptStatus"].get("skipped_memory"):
            msg += (f" · {st['transcriptStatus']['skipped_memory']} reels had no Facebook captions: Whisper needs 4096 MB run memory "
                    f"(this run: {mem_mb()} MB), so it was skipped and not charged")
        if ctx.wmodel_mapped:
            msg += (f" · whisperModel '{ctx.wmodel_requested}' was requested; 'small' is deprecated, so Whisper ran with the 'base' model"
                    if ctx.wmodel_requested == "small" else
                    f" · whisperModel '{ctx.wmodel_requested}' is not supported, so Whisper ran with the 'base' model")
        if ctx.budget_hit: msg += " · Run time budget reached: listing/Whisper stopped early (skipped_time_limit rows are not charged for Whisper)."
        st["timeBudgetReached"] = ctx.budget_hit
        if st["reels"]: msg += " · Did this help? A rating helps others find it."
        await Actor.set_status_message(msg, is_terminal=True)
