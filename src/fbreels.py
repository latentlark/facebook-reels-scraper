"""Facebook Reels logged-out fetch, page listing and parsing. Never logs proxy URLs or credentials."""
from __future__ import annotations
import html as _html, json, re, time, zlib
from datetime import datetime, timezone
import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
NAV = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9",
       "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
       "Accept-Encoding": "gzip, deflate", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document",
       "Sec-Fetch-Site": "none", "Upgrade-Insecure-Requests": "1"}
DOC_TAB = "29612353018370782"  # ProfileCometAppCollectionReelsRendererPaginationQuery (drifts; overridable)
Q_TAB = "ProfileCometAppCollectionReelsRendererPaginationQuery"
PV_DEFAULT = ["__relay_internal__pv__CometAudioLanguageUtils_comet_translations_revamp_preferred_languages_gkrelayprovider", "__relay_internal__pv__CometReels_enable_e2e_logging_gkrelayprovider", "__relay_internal__pv__FBReelsMediaFooter_comet_enable_reels_ads_gkrelayprovider", "__relay_internal__pv__FBReels_deprecate_short_form_video_context_gkrelayprovider", "__relay_internal__pv__FBReels_enable_view_dubbed_audio_type_gkrelayprovider", "__relay_internal__pv__FBUnifiedVideoCometVideoMedia_comet_photosensitive_content_warning_gkrelayprovider", "__relay_internal__pv__FBUnifiedVideoDescriptionWithEntities_comet_translations_revamp_sync_caption_with_audio_gkrelayprovider", "__relay_internal__pv__FBUnifiedVideoFeedbackBar_comet_reels_save_button_gkrelayprovider", "__relay_internal__pv__FBUnifiedVideoMediaContentContainer_comet_video_document_picture_in_picture_gkrelayprovider", "__relay_internal__pv__FBUnifiedVideoMediaContentContainer_enable_chapters_pill_gkrelayprovider", "__relay_internal__pv__FBUnifiedVideoMediaFooter_comet_enable_reels_ads_gkrelayprovider", "__relay_internal__pv__FBUnifiedVideoMediaFooter_enable_ai_embodiment_chat_pill_gkrelayprovider", "__relay_internal__pv__FBUnifiedVideoMediaFooter_enable_meta_ai_pill_gkrelayprovider", "__relay_internal__pv__FBUnifiedVideoMediaFooter_enable_video_augment_pills_gkrelayprovider", "__relay_internal__pv__FBUnifiedVideoMediaFooter_organic_ad_cta_on_comet_gkrelayprovider", "__relay_internal__pv__FBUnifiedVideoMediaHeaderControls_enable_chapters_pill_gkrelayprovider", "__relay_internal__pv__FBUnifiedVideoMenu_fb_reels_ranking_debug_tool_gkrelayprovider", "__relay_internal__pv__FBUnifiedVideoPlayerScrubber_fb_comet_vpv_heatmap_gkrelayprovider", "__relay_internal__pv__ShouldEnableBakedInTextUnifiedVideorelayprovider", "__relay_internal__pv__usePushPipEngagementCounts_comet_video_document_picture_in_picture_gkrelayprovider"]
RESERVED = {"reel", "reels", "watch", "share", "videos", "login", "plugins", "profile.php", "groups", "events", "pages"}
TRANSLATED = ("translat", "übersetzt", "traduc", "tradu", "terjemahan", "dịch", "แปล", "अनुव")


class Retryable(Exception):
    pass


def new_session(proxy_url: str | None = None) -> requests.Session:
    s = requests.Session(); s.headers.update(NAV)
    if proxy_url:
        s.proxies = {"http": proxy_url, "https": proxy_url}
    return s


def fetch(S, url, method="GET", max_secs=45, max_bytes=None, **kw):
    """Streamed fetch with a hard wall-clock cap. Returns (status, final_url, text, wire_bytes)."""
    t = time.time()
    r = S.request(method, url, stream=True, timeout=(8, 20), **kw)
    chunks, n = [], 0
    try:
        while True:
            c = r.raw.read(65536, decode_content=False)
            if not c:
                break
            chunks.append(c); n += len(c)
            if time.time() - t > max_secs:
                raise Retryable(f"body>{max_secs}s")
            if max_bytes and n > max_bytes:
                raise Retryable("body too large")
    finally:
        r.close()
    raw = b"".join(chunks); enc = r.headers.get("Content-Encoding", "")
    body = zlib.decompress(raw, 47 if enc == "gzip" else 15) if raw and enc in ("gzip", "deflate") else raw
    return r.status_code, r.url, body.decode("utf-8", "replace"), len(raw)


def get_bytes(S, url, max_secs=60, max_bytes=60_000_000):
    t = time.time()
    with S.get(url, stream=True, timeout=(8, 20), headers={"Referer": "https://www.facebook.com/", "Accept": "*/*",
                                                         "Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty"}) as r:
        if r.status_code != 200:
            raise Retryable(f"media http {r.status_code}")
        out = bytearray()
        for c in r.iter_content(65536):
            out += c
            if time.time() - t > max_secs or len(out) > max_bytes:
                raise Retryable("media too slow/large")
        return bytes(out)


# ---------------- input parsing ----------------
def parse_input(item):
    """-> ('reel', id, url) | ('page', handle_or_path, url) | None"""
    u = (item.get("url") if isinstance(item, dict) else item) or ""
    u = u.strip()
    if not u:
        return None
    if re.fullmatch(r"\d{8,}", u):
        return ("reel", u, f"https://www.facebook.com/reel/{u}")
    if not re.match(r"https?://", u):
        h = u.lstrip("@").strip("/")
        if re.fullmatch(r"[A-Za-z0-9.\-_]{2,80}", h) and h.lower() not in RESERVED:
            return ("page", h, f"https://www.facebook.com/{h}/reels/")
        return None
    if re.match(r"https?://(?:www\.)?fb\.watch/", u, re.I):
        return ("share", None, u)
    m = re.match(r"https?://(?:www\.|m\.|web\.|mbasic\.)?(?:facebook|fb)\.com/(.*)", u, re.I)
    if not m:
        return None
    path = m.group(1)
    for pat in (r"reels?/(\d{8,})", r"watch/?\?(?:.*&)?v=(\d{8,})", r"[^/]+/videos/(?:[^/]+/)?(\d{8,})", r"video\.php\?(?:.*&)?v=(\d{8,})"):
        mm = re.match(pat, path)
        if mm:
            return ("reel", mm.group(1), f"https://www.facebook.com/reel/{mm.group(1)}")
    if path.startswith("share/"):
        return ("share", None, u)
    mm = re.match(r"profile\.php\?(?:.*&)?id=(\d+)", path)
    if mm:
        return ("page", f"profile.php?id={mm.group(1)}&sk=reels_tab", f"https://www.facebook.com/profile.php?id={mm.group(1)}&sk=reels_tab")
    mm = re.match(r"([A-Za-z0-9.\-_]{2,80})/?(?:reels/?)?(?:[?#].*)?$", path)
    if mm and mm.group(1).lower() not in RESERVED:
        return ("page", mm.group(1), f"https://www.facebook.com/{mm.group(1)}/reels/")
    return None


# ---------------- JSON extraction ----------------
def json_roots(text: str):
    """All JSON roots in an HTML page (script tags) or a GraphQL multi-line response."""
    out = []
    if text.lstrip().startswith(("{", "for (;;);")):
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("for (;;);"):
                line = line[9:]
            if line.startswith("{"):
                try: out.append(json.loads(line))
                except Exception: pass
        return out
    for m in re.finditer(r'<script type="application/json"[^>]*>(.*?)</script>', text, re.S):
        try: out.append(json.loads(m.group(1)))
        except Exception: pass
    return out


def walk(o):
    st = [o]
    while st:
        x = st.pop()
        if isinstance(x, dict):
            yield x; st.extend(x.values())
        elif isinstance(x, list):
            st.extend(x)


def _num(v):
    if v is None: return None
    if isinstance(v, (int, float)): return int(v)
    s = str(v).strip().replace(",", "").replace("\u00a0", "")
    m = re.fullmatch(r"([\d.]+)\s*([KkMmBb]?)", s)
    if not m: return None
    return int(float(m.group(1)) * {"": 1, "k": 1e3, "m": 1e6, "b": 1e9}[m.group(2).lower()])


ORIG_HINTS = ("auto-generated", "autogenerated", "generated", "uploaded", "by the creator", "manual")


def _is_orig(loc, n_tracks=2):
    """Translated-track labels are localised into the *target* language (e.g. Urdu/Thai), so we cannot
    blacklist 'translated' words. Original tracks are labelled in the UI language (en): 'Auto-generated'."""
    m = (loc.get("localized_creation_method") or "").lower()
    if any(t in m for t in TRANSLATED):
        return False
    return any(h in m for h in ORIG_HINTS) or (n_tracks == 1 and not m)


def extract_reels(roots):
    """-> {videoId: record} from any FB payload (reel page, reels tab, GraphQL page)."""
    fbk, nodes = {}, []
    for root in roots:
        for d in walk(root):
            if isinstance(d.get("short_form_video_context"), dict):
                nodes.append(d)
            fid = d.get("id")
            if isinstance(fid, str) and fid.startswith("ZmVlZGJhY2s6") and len(d) > 2:
                fbk.setdefault(fid, {}).update({k: v for k, v in d.items() if v is not None})
    out = {}
    for d in nodes:
        s = d["short_form_video_context"]; pv = s.get("playback_video") or {}
        vid = pv.get("id") or (s.get("video") or {}).get("id") or (d.get("video") or {}).get("id")
        if not vid: continue
        vo = s.get("video_owner") or {}; leg = pv.get("videoDeliveryLegacyFields") or {}
        f = fbk.get((d.get("feedback") or {}).get("id"), {})
        ur = f.get("unified_reactors") or {}
        locs = pv.get("video_available_captions_locales") or []
        ct = d.get("creation_time")
        rec = {
            "reelId": vid, "url": f"https://www.facebook.com/reel/{vid}", "postId": d.get("post_id"),
            "caption": ((d.get("message") or {}).get("text")),
            "createdAt": datetime.fromtimestamp(ct, timezone.utc).isoformat().replace("+00:00", "Z") if isinstance(ct, int) else None,
            "durationSecs": pv.get("length_in_second"),
            "playCount": _num(s.get("play_count_reduced")), "playCountText": s.get("play_count_reduced"),
            "reactionCount": ur.get("count") if isinstance(ur, dict) else None,
            "commentCount": f.get("total_comment_count"),
            "shareCount": _num(f.get("share_count_reduced")),
            "owner": {"id": vo.get("id"), "name": vo.get("name"), "url": vo.get("url"), "isVerified": vo.get("is_verified"),
                      "type": s.get("video_owner_type") or vo.get("__typename")},
            "audioTrack": s.get("track_title"), "isOriginalAudio": s.get("is_original_audio_on_facebook"),
            "width": pv.get("width"), "height": pv.get("height"),
            "thumbnailUrl": ((pv.get("preferred_thumbnail") or {}).get("image") or {}).get("uri") or (pv.get("thumbnailImage") or {}).get("uri"),
            "videoUrlSd": leg.get("browser_native_sd_url"), "videoUrlHd": leg.get("browser_native_hd_url"),
            "captionTracks": [{"locale": l.get("locale"), "type": "original" if _is_orig(l, len(locs)) else "translated",
                               "label": l.get("localized_creation_method"), "_url": l.get("captions_url")} for l in locs],
            "_dash": leg.get("dash_manifest_xml_string"),
        }
        old = out.get(vid)
        if old:  # merge: keep the most complete value per field; union caption tracks by locale
            have = {t["locale"] for t in old.get("captionTracks") or []}
            old["captionTracks"] = (old.get("captionTracks") or []) + [t for t in rec["captionTracks"] if t["locale"] not in have]
            for k, v in rec.items():
                if old.get(k) in (None, [], "") and v not in (None, [], ""):
                    old[k] = v
            if isinstance(old.get("owner"), dict):
                for k, v in rec["owner"].items():
                    if old["owner"].get(k) is None: old["owner"][k] = v
        else:
            out[vid] = rec
    return out


def audio_url(dash_xml: str | None):
    """Lowest-bitrate audio representation BaseURL from the DASH manifest."""
    if not dash_xml: return None
    best = None
    for aset in re.findall(r"<AdaptationSet[^>]*>(.*?)</AdaptationSet>", dash_xml, re.S):
        if "audio" not in aset: continue
        for rep in re.findall(r"<Representation([^>]*)>(.*?)</Representation>", aset, re.S):
            bw = re.search(r'bandwidth="(\d+)"', rep[0]); bu = re.search(r"<BaseURL>(.*?)</BaseURL>", rep[1], re.S)
            if bu and ("audio" in rep[0] or "audio" in aset[:300]):
                b = int(bw.group(1)) if bw else 1 << 30
                if best is None or b < best[0]: best = (b, _html.unescape(bu.group(1)))
    if best: return best[1]
    m = re.search(r'contentType="audio".*?<BaseURL>(.*?)</BaseURL>', dash_xml, re.S)
    return _html.unescape(m.group(1)) if m else None


def parse_srt(txt: str):
    segs = []
    for blk in re.split(r"\r?\n\r?\n+", txt.strip()):
        lines = [l for l in blk.splitlines() if l.strip()]
        ti = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if ti is None: continue
        a, b = [x.strip() for x in lines[ti].split("-->")[:2]]
        def sec(x):
            x = x.replace(",", ".").split()[0]; p = x.split(":")
            return round(float(p[-1]) + 60 * int(p[-2]) + 3600 * (int(p[-3]) if len(p) > 2 else 0), 3)
        text = " ".join(l.strip() for l in lines[ti + 1:]).strip()
        if text:
            try: segs.append({"start": sec(a), "end": sec(b), "text": re.sub(r"<[^>]+>", "", text)})
            except Exception: pass
    return segs


# ---------------- page classification ----------------
def classify(code, final, h, vid=None):
    if code in (429, 500, 502, 503, 504): return "retry"
    if code == 404: return "not_found"
    if code != 200: return "retry"
    if "/login" in final or "login.php" in final: return "login_wall"
    if "short_form_video_context" not in h:
        if len(h) < 200000: return "retry"  # stub / challenge
        return "not_found"  # full page but no reel (deleted / not a reel)
    if vid and vid not in h: return "not_found"
    return "ok"


# ---------------- page listing ----------------
def page_state(h):
    lsd = re.search(r'"LSD",\[\],\{"token":"([^"]+)"', h)
    i = h.find('"has_next_page":true'); cur = cid = None
    if i > 0:
        c = re.search(r'"end_cursor":"([^"]+)"', h[max(0, i - 400):i]); cur = c and c.group(1)
        c = re.search(r'\},"id":"([^"]+)"', h[i:i + 600]); cid = c and c.group(1)
    g = lambda p: (re.search(p, h) or [None, ""])[1]
    pvv = {k: (v == "true") for k, v in re.findall(r'"(__relay_internal__pv__\w+)":(true|false)', h)}
    return dict(lsd=lsd and lsd.group(1), cur=cur, cid=cid, pvv=pvv,
                tok={"__hs": g(r'"haste_session":"([^"]+)"'), "__rev": g(r'"__spin_r":(\d+)'), "__hsi": g(r'"hsi":"(\d+)"'),
                     "__spin_t": g(r'"__spin_t":(\d+)')})


def gql(S, st, var, ref, doc=DOC_TAB, name=Q_TAB):
    lsd = st["lsd"]; t = st["tok"]
    f = {"av": "0", "__aaid": "0", "__user": "0", "__a": "1", "__req": "a", "__hs": t["__hs"], "dpr": "1", "__ccg": "EXCELLENT",
         "__rev": t["__rev"], "__hsi": t["__hsi"], "__comet_req": "15", "lsd": lsd, "jazoest": "2" + str(sum(ord(c) for c in lsd)),
         "__spin_r": t["__rev"], "__spin_b": "trunk", "__spin_t": t["__spin_t"], "fb_api_caller_class": "RelayModern",
         "fb_api_req_friendly_name": name, "variables": json.dumps(var, separators=(",", ":")), "server_timestamps": "true", "doc_id": doc}
    return fetch(S, "https://www.facebook.com/api/graphql/", "POST", data=f, max_secs=40,
                 headers={"X-FB-LSD": lsd, "X-FB-Friendly-Name": name, "Origin": "https://www.facebook.com", "Referer": ref,
                          "Content-Type": "application/x-www-form-urlencoded", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty",
                          "Sec-Fetch-Site": "same-origin"})


def ordered_ids(roots):
    ids = []
    for root in roots:
        for d in walk(root):
            if isinstance(d.get("profile_reel_node"), dict):
                n = d["profile_reel_node"].get("node") or {}
                v = ((n.get("short_form_video_context") or {}).get("playback_video") or {}).get("id") or (n.get("video") or {}).get("id")
                if v and v not in ids: ids.append(v)
    return ids


def list_page(S, tab_url, want, doc=DOC_TAB, pv_names=None, tab_secs=60, sleep=0.4, on_batch=None):
    """Reels tab + GraphQL pagination. on_batch(list_of_records) is called as reels arrive.
    Returns dict(n, calls, wireBytes, err)."""
    code, final, h, w = fetch(S, tab_url, max_secs=tab_secs)
    wire = w; calls = 1
    if code != 200 or "/login" in final:
        raise Retryable(f"tab http {code}" + (" login" if "/login" in final else ""))
    st = page_state(h)
    roots = json_roots(h); recs = extract_reels(roots); order = ordered_ids(roots) or list(recs)
    seen = []
    def emit(order, recs):
        batch = []
        for v in order:
            if v in recs and v not in seen and len(seen) < want:
                seen.append(v); batch.append(recs[v])
        if batch and on_batch: on_batch(batch)
        return len(batch)
    emit(order, recs); del h, roots
    if not seen and not st.get("lsd"):
        raise Retryable("tab stub (no lsd)")
    cur = st.get("cur"); err = None
    names = list(pv_names or PV_DEFAULT)
    while len(seen) < want and cur and st.get("cid"):
        var = {"count": 10, "cursor": cur, "id": st["cid"], "renderLocation": "timeline", "scale": 1, "useDefaultActor": False}
        for n in names: var[n] = st["pvv"].get(n, False)
        code, _, t, w = gql(S, st, var, tab_url, doc=doc); calls += 1; wire += w
        if code != 200:
            err = f"gql_http_{code}"; break
        if len(t) < 6000 and ("missing_required_variable_value" in t or '"errors"' in t):
            if names is not None and set(st["pvv"]) - set(names):  # schema drift: retry once with all PVs seen on the page
                names = sorted(set(names) | set(st["pvv"])); continue
            err = "listing_schema_drift"; break
        roots = json_roots(t); recs = extract_reels(roots)
        if not emit(ordered_ids(roots) or list(recs), recs):
            err = None if len(seen) >= want else "no_new_reels"; break
        pi = re.findall(r'"end_cursor":"([^"]+)","has_next_page":(\w+)', t)
        if not pi or pi[-1][1] != "true": break
        cur = pi[-1][0]; time.sleep(sleep)
    if not cur and len(seen) < want and calls == 1:
        err = err or "no_more_reels"
    return {"n": len(seen), "calls": calls, "wireBytes": wire, "err": err}
