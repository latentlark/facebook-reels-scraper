# Facebook Reels Scraper + Transcripts

Turn public **Facebook Reels** into a spreadsheet: one row per reel with caption, plays, reactions, comments, shares, owner, video links **and a transcript of what is said**. Paste reel links, or just page names like `cnn`, `garyvee` or `facebook.com/bbcnews/reels`.

No login, no cookies, no browser and no residential proxy needed.

## What people use it for
- **Competitor and creator research:** pull a page's latest reels with plays and engagement, read the opening lines of each transcript (the hook), and see which topics and formats get watched.
- **Reel to text:** turn a reel, or a whole page of reels, into plain text, timed segments or SRT subtitles for blog posts, captions, translations or quotes.
- **Daily monitoring:** schedule a few brand, publisher or creator pages with a small `maxReelsPerPage` and get new reels with their transcripts every morning.
- **AI and NLP datasets:** spoken text with detected language for summaries, topic tagging or sentiment.
- **Influencer and ad vetting:** check what a creator actually says on camera before a partnership.

## Quick start (first run in under a minute)
1. Click **Start**. The form is prefilled with **3 public reels that have Facebook captions** (GaryVee, Jamie Oliver and Gordon Ramsay) and transcripts on `native` (Facebook's own captions, no Whisper needed).
2. Wait about 5-20 seconds.
3. Open the **Reels** table: 3 rows with reactions, comments, shares, owner and video links, each with a **transcript** (`transcriptStatus: ok`, `transcriptSource: facebook_captions`).

**Cost of the prefilled run (Free plan): about $0.013** (start $0.005 at the default 1024 MB, plus 3 reels x $0.0025). Facebook-caption transcripts are included in the reel price.

### Your second run: your own pages, with transcripts for every reel that has speech
The demo reels were picked because they have Facebook captions. Most reels do not: in our test runs of news and brand pages, only about 2-11% had them. If you keep `native`, those reels come back with `no_captions` and an empty transcript. To get transcripts for them, let the built-in Whisper speech-to-text fill the gaps:

1. Replace the demo links with your page, for example `cnn` or `https://www.facebook.com/bbcnews/reels/`.
2. Set **Max reels per page** (for example 20).
3. Set **Transcripts** to `auto` (Facebook captions first, Whisper for the rest).
4. In **Run options**, set **Memory** to **4096 MB**. At the default 1024 MB, Whisper is skipped for free and those reels show `skipped_memory`.

```json
{"startUrls": ["cnn"], "maxReelsPerPage": 20, "transcriptMode": "auto"}
```
Run with 4096 MB. Cost on the Free plan: $0.02 start + 20 x $0.0025 reels + up to 20 x $0.006 Whisper = **at most about $0.19**. Reels with Facebook captions, music-only reels and unclear audio are not charged for Whisper.

## Input
| Field | What it does | Default |
|---|---|---|
| `startUrls` | Reel links (`/reel/123…`, `/watch?v=…`, `/<page>/videos/…`, `fb.watch/…`, `/share/r/…`), page URLs (`facebook.com/cnn`, `facebook.com/cnn/reels`) or bare handles (`cnn`, `@bbcnews`). Mix freely. | 3 demo reels (prefilled) |
| `maxReelsPerPage` | Newest reels per page (page URLs/handles only), up to 2000 | 20 |
| `transcriptMode` | `auto` (Facebook captions, then Whisper), `native` (captions only), `whisper` (always Whisper), `none` (metadata only) | `auto`; the prefilled demo uses `native` |
| `whisperModel` | `base`. The former `small` option is deprecated: a request for `small` still works but runs as `base`, and the run status says so | `base` |
| `transcriptLanguage` | Optional spoken-language hint (`en`, `de`, `es` …); empty = auto-detect per reel | - |
| `maxWhisperTranscripts` | Hard cap on Whisper transcripts per run | 200 |
| `maxWhisperDurationSecs` | Skip Whisper for longer reels (metadata is still returned) | 180 |
| `includeSegments` / `includeSrt` / `includeVideoUrls` | Timed segments, SRT subtitles, signed video URLs | on / off / on |
| `proxyMode` | `auto` (direct first, Apify datacenter proxy as fallback), `proxy`, `none` | `auto` |

### Ready-to-paste examples

**1. A competitor page: latest 20 reels with transcripts** (run with 4096 MB, at most about $0.19)
```json
{"startUrls": ["garyvee"], "maxReelsPerPage": 20, "transcriptMode": "auto"}
```

**2. Three competitor pages side by side: latest 10 reels each, stats and Facebook captions only** (default 1024 MB, about $0.08)
```json
{"startUrls": ["RedBull", "Vogue", "garyvee"], "maxReelsPerPage": 10, "transcriptMode": "native"}
```

**3. Reel to text with SRT subtitles** (run with 4096 MB, about $0.046)
```json
{"startUrls": ["https://www.facebook.com/reel/4493602320898741", "https://www.facebook.com/reel/1084219157777662", "https://www.facebook.com/reel/1586712626092702"], "transcriptMode": "auto", "includeSrt": true}
```

**Metadata only, cheapest** (default 1024 MB, $0.005 start + $0.0025 per reel)
```json
{"startUrls": ["https://www.facebook.com/NatGeo"], "maxReelsPerPage": 50, "transcriptMode": "none"}
```

## Output
One row per reel. This is a real row from the prefilled run (shortened):
```json
{
  "url": "https://www.facebook.com/reel/1586712626092702",
  "reelId": "1586712626092702",
  "caption": "We come to this place for perfection (and Beef Wellington). Welcome to Hells Kitchen 🔥",
  "createdAt": "2026-10-23T14:59:49Z",
  "durationSecs": 24.45,
  "playCount": null,
  "reactionCount": 2144,
  "commentCount": 41,
  "shareCount": 52,
  "owner": {"name": "Gordon Ramsay", "url": "https://www.facebook.com/gordonramsay", "isVerified": true},
  "transcript": "We come to this place for perfection. We sit at these tables to feel something real, to taste, to experience, to connect. …",
  "segments": [
    {"start": 0, "end": 3.601, "text": "We come to this place for perfection. We sit at these"},
    {"start": 3.601, "end": 7.121, "text": "tables to feel something real, to taste, to experience, to"}
  ],
  "transcriptSource": "facebook_captions",
  "transcriptLanguage": "en_US",
  "transcriptStatus": "ok",
  "status": "ok"
}
```
`playCount` is filled in page mode only (single reel links do not expose plays when logged out).

Fields: `url`, `reelId`, `postId`, `inputUrl`, `sourcePage`, `caption`, `createdAt`, `durationSecs`, `width`/`height`, `playCount`, `reactionCount`, `commentCount`, `shareCount`, `owner.*`, `thumbnailUrl`, `videoUrlSd`, `videoUrlHd`, `audioTrack`, `isOriginalAudio`, `captionTracks` (every caption Facebook offers, original and translated), `transcript`, `segments`, `srt`, `transcriptLanguage`, `transcriptSource` (`facebook_captions` or `whisper`), `transcriptStatus`.

The dataset has two views, **Reels** and **Transcripts only**. The `OUTPUT` record has a run summary (per-page counts, transcript statuses, Whisper seconds).

### Transcript status
| transcriptStatus | Meaning | Whisper charged? |
|---|---|---|
| `ok` | Transcript returned | yes, only if the source is `whisper` |
| `no_speech` | Music, ambience or silence. No made-up text like "Thank you." | no |
| `low_confidence` | Song lyrics, chants or very short or unclear speech; text returned but flagged | no |
| `skipped_budget` / `skipped_duration` | Over your Whisper cap or length limit | no |
| `skipped_memory` | Run memory below 2048 MB (the default is 1024 MB), so Whisper was skipped. Re-run with 4096 MB | no |
| `skipped_time_limit` | The run reached its time budget before this transcript started | no |
| `no_captions` | `native` mode and Facebook has no captions. Use `auto` with 4096 MB to transcribe it with Whisper | no |
| `not_requested` | `none` mode (metadata only) | no |
| `no_audio` / `error` | No audio track, or the transcript failed | no |

## Pricing
Pay per event, with volume discounts on higher Apify plans:

| Event | What it is | Free plan | Bronze | Silver | Gold+ |
|---|---|---|---|---|---|
| `apify-actor-start` | Once per run, per GB of memory (default 1024 MB = 1 event; 4096 MB for Whisper = 4 events) | $0.005 | $0.005 | $0.005 | $0.005 |
| `reel` | One reel row with metadata; a Facebook-caption transcript is included | $0.0025 | $0.0022 | $0.002 | $0.0017 |
| `whisper-transcript` | Add-on, only when Whisper returns a transcript with status `ok` | $0.006 | $0.0054 | $0.0048 | $0.0042 |

The `whisper-transcript` prices in this table take effect on 7 January 2027. Until then the previous prices apply: $0.004 Free, $0.0036 Bronze, $0.0032 Silver, $0.0028 Gold+. The `reel` and start prices are unchanged.

**Plain version (Free plan):** $0.0025 per reel (a quarter of a cent), plus $0.006 for each reel that Whisper transcribes, plus a start fee of $0.005 at the default memory or $0.02 at 4096 MB. You never pay for error rows, duplicates, music-only reels or skipped transcripts.

**Per-run cost examples (Free plan):**
| Run | Memory | Start | Reels | Whisper (max) | Total |
|---|---|---|---|---|---|
| Prefilled demo: 3 reels with Facebook captions | 1024 MB | $0.005 | 3 x $0.0025 = $0.0075 | 0 | **about $0.013** |
| 1 page, 20 reels, `auto` transcripts | 4096 MB | $0.02 | 20 x $0.0025 = $0.05 | up to 20 x $0.006 = $0.12 | **at most about $0.19** |
| 3 pages x 10 reels, `native` | 1024 MB | $0.005 | 30 x $0.0025 = $0.075 | 0 | **about $0.08** |
| 100 reels, `native` | 1024 MB | $0.005 | $0.25 | 0 | **about $0.26** |
| 100 reels, `auto` (about 60 need Whisper and have speech) | 4096 MB | $0.02 | $0.25 | about $0.24 | **about $0.51** |
| 1,000 reels from 20 pages, `native` | 1024 MB | $0.005 | $2.50 | 0 | **about $2.51** |

- **Free:** `invalid_input`, `not_found`, `no_reels`, `page_error` and `error` rows, duplicates, and every transcript status other than Whisper `ok`.
- Set **Max total charge per run** in the run options to cap spend. The Actor stops cleanly when the cap is reached. `maxWhisperTranscripts` caps the Whisper add-on separately.

## Memory and speed
Measured on the Apify platform (Nov 2026):

| Job | Memory | Peak memory used | Speed |
|---|---|---|---|
| Metadata + Facebook captions (`native` / `none`), 100-110 reels from 5 pages | **1024 MB (default)** | about 380-450 MB | about 20-40 s |
| Whisper transcripts (`auto` / `whisper`) | **4096 MB (recommended)** | about 850-890 MB | about 45 s of processing per minute of speech (one full vCPU) |
| Whisper transcripts | 2048 MB (minimum) | about 890 MB | about 2 minutes per minute of speech (half a vCPU) |

- Leave the default **1024 MB** for metadata and captions: it is the cheapest start fee (1 event) and fast.
- For Whisper, set **Memory: 4096 MB** in the run options. Below 2048 MB, Whisper is skipped for free (`skipped_memory`) and the run status tells you so.
- Long Whisper jobs stop cleanly before the run timeout: unfinished transcripts get `skipped_time_limit` and are not charged.

## Limitations
- Only public reels are supported; private, age-gated, login-only or region-locked content is not.
- `playCount` comes from page listings. Single reel links do not expose it when logged out.
- Video and thumbnail URLs are signed by Facebook and expire after a few hours, so download them soon after the run.
- Some pages have no reels tab; they return a free `no_reels` row.
- Network: direct connection first, Apify datacenter proxy as fallback. No residential proxy needed.
- Facebook changes its internals often. If a page returns `page_error`, please open an issue and we will fix it fast.

## FAQ
**Why did I get 0 results?** Check that the page is public and actually has a Reels tab (open `facebook.com/<page>/reels` in a private browser window). Pages without reels return a `no_reels` row. Reel links that were deleted or made private return `not_found`. Neither is charged.

**Why do my reels say `no_captions` and have no transcript?** The run used `native`, which only returns Facebook's own captions, and most reels do not have them. Set **Transcripts** to `auto` and **Memory** to **4096 MB** to transcribe them with Whisper.

**Why do my reels say `skipped_memory`?** Transcripts were set to `auto` or `whisper`, but the run had less than 2048 MB memory (the default is 1024 MB). Set **Memory: 4096 MB** in the run options and run again. Skipped reels were not charged for Whisper.

**How much will my run cost?** About $0.0025 per reel, plus $0.006 per Whisper transcript, plus $0.005 or $0.02 start fee. See the table under Pricing, and use **Max total charge per run** if you want a hard cap.

**Which languages work?** Whisper auto-detects about 100 languages. Set `transcriptLanguage` if you know the language, for better accuracy on short reels.

**Can I get subtitles or only the transcripts?** Turn on **Include SRT subtitles** for an `srt` string per reel, or open the **Transcripts only** dataset view, or export with the fields `url,transcript`.

**Do I need a Facebook account or cookies?** No. Everything is public data, fetched logged-out.

**Can I run it every day?** Yes. Create a schedule with your pages and a small `maxReelsPerPage`; duplicates inside a run are removed and never charged.

**Is this legal?** It only reads publicly available data. You are responsible for how you use it, including GDPR and Facebook's terms. Do not collect personal data you do not need.

Questions or a page that does not work? Open an issue on the Actor's Issues tab and we will look at it.

The LatentLark team

## More from LatentLark
- [Creator Commerce Competitor Finder (LTK & ShopMy)](https://apify.com/latentlark/creator-commerce-competitor-finder): find which creators promote any brand on LTK and ShopMy, with clicks, product counts and social links, plus new-affiliate alerts. No login.
- [TikTok Transcript Scraper](https://apify.com/latentlark/tiktok-transcript): transcripts of TikTok videos.
- [TikTok Ads Library Scraper](https://apify.com/latentlark/tiktok-ads-library): TikTok EU Ad Library and Top Ads.
- [Google Trends Compare](https://apify.com/latentlark/google-trends-compare): unlimited keywords on one Google Trends scale.
- [Google Ads Transparency & LinkedIn Ad Library Scraper](https://apify.com/latentlark/competitor-ads-monitor): your competitors' ads.
- [Google Sheets Export & Import (No OAuth)](https://apify.com/latentlark/sheets-export): send any dataset to Google Sheets.
