import asyncio
import hashlib
import html
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from playwright.async_api import async_playwright

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
BASE_URL = "https://www.aparat.com"


class AparatError(RuntimeError):
    pass


MAX_DESCRIPTION_LENGTH = 2000

_EMOJI_RE = re.compile(
    "["
    "\U0001F1E0-\U0001F1FF"
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0000FE0E\U0000FE0F"
    "\U0000200D"
    "]+",
    flags=re.UNICODE,
)


def normalize_aparat_description(text: str) -> str:
    """Normalize Aparat description: plain text only, no HTML entities/emojis/©, em-dash to hyphen, preserve line breaks."""
    s = html.unescape(text or "")
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("\u2014", "-")  # em-dash -> hyphen
    s = s.replace("\u00a9", "")   # drop copyright symbol ©
    s = _EMOJI_RE.sub("", s)
    lines = [line.rstrip(" \t") for line in s.split("\n")]
    return "\n".join(lines).strip("\n")


def build_description_from_parts(parts: dict[str, Any]) -> str:
    """Build structured plain-text description from title, intro, sections, and footer."""
    blocks: list[str] = []
    title = (parts.get("title") or "").strip()
    if title:
        blocks.append(title)

    intro = (parts.get("intro") or "").strip()
    if intro:
        blocks.append(intro)

    for sec in parts.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        heading = (sec.get("heading") or "").strip()
        lines: list[str] = []
        if sec.get("items"):
            lines = [f"• {str(it).strip()}" for it in sec["items"] if str(it).strip()]
        elif sec.get("text"):
            txt = str(sec["text"]).strip()
            if txt:
                lines = [txt]
        if lines:
            block = (f"{heading}:\n" if heading else "") + "\n".join(lines)
            blocks.append(block)

    footer = (parts.get("footer") or "").strip()
    if footer:
        blocks.append(footer)

    return "\n\n".join(blocks)


def build_embed_codes(uid: str) -> dict[str, str]:
    """Generate Aparat iframe and script embed snippets for a video UID."""
    iframe = (
        f'<div class="h_iframe-aparat_embed_frame">'
        f'<span style="display: block;padding-top: 57%"></span>'
        f'<iframe src="https://www.aparat.com/video/video/embed/videohash/{uid}/vt/frame" '
        f'allowFullScreen="true" webkitallowfullscreen="true" mozallowfullscreen="true"></iframe>'
        f"</div>"
    )
    script = (
        f'<div id="{uid}">'
        f'<script type="text/JavaScript" '
        f'src="https://www.aparat.com/embed/{uid}?data[rnddiv]={uid}&data[responsive]=yes">'
        f"</script></div>"
    )
    return {"embed_iframe": iframe, "embed_script": script}


class AparatClient:
    """Async Aparat client using v1 JSON API with Playwright headless fallback."""

    def __init__(self) -> None:
        self.tmp_dir = Path(os.getenv("TMP_UPLOAD_DIR", "/app/tmp_uploads"))
        self.data_dir = Path(os.getenv("DATA_DIR", "/app/data"))
        self.state_file = self.data_dir / "pw_storage_state.json"
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._auth_lock = asyncio.Lock()

    @property
    def username(self) -> str:
        return os.getenv("APARAT_USERNAME", "").strip()

    @property
    def password(self) -> str:
        return os.getenv("APARAT_PASSWORD", "").strip()

    @property
    def expected_channel(self) -> str:
        return os.getenv("APARAT_CHANNEL_NAME", "").strip()

    def credentials_configured(self) -> bool:
        return bool(self.username and self.password)

    def _load_cookies_dict(self) -> dict[str, str]:
        if not self.state_file.exists():
            return {}
        try:
            state = json.loads(self.state_file.read_text(encoding="utf-8"))
            return {
                c["name"]: c["value"]
                for c in state.get("cookies", [])
                if "aparat.com" in c.get("domain", "")
            }
        except Exception:
            return {}

    def _http(self, with_cookies: bool = True) -> httpx.AsyncClient:
        headers = {
            "User-Agent": BROWSER_UA,
            "Accept": "application/json, text/plain, */*",
            "Referer": f"{BASE_URL}/",
            "Origin": BASE_URL,
        }
        cookies = self._load_cookies_dict() if with_cookies else {}
        return httpx.AsyncClient(
            headers=headers,
            cookies=cookies,
            timeout=httpx.Timeout(60.0, connect=15.0),
            follow_redirects=True,
        )

    async def _playwright_login(self) -> dict[str, Any]:
        if not self.credentials_configured():
            raise AparatError(
                "APARAT_USERNAME / APARAT_PASSWORD are not configured in .env on the server."
            )

        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            context = await browser.new_context(
                user_agent=BROWSER_UA,
                locale="fa-IR",
            )
            page = await context.new_page()
            try:
                await page.goto(f"{BASE_URL}/signin", wait_until="domcontentloaded", timeout=45000)
                await page.wait_for_timeout(1500)

                # Step 1: enter username/phone/email
                user_input = page.locator(
                    'input[name="account"], input[name="username"], input[type="text"], input[type="email"]'
                ).first
                await user_input.wait_for(state="visible", timeout=15000)
                await user_input.fill(self.username)

                submit_btn = page.locator('button[type="submit"]').first
                await submit_btn.click()
                await page.wait_for_timeout(1500)

                # Step 2: enter password
                pass_input = page.locator('input[type="password"]').first
                await pass_input.wait_for(state="visible", timeout=15000)
                await pass_input.fill(self.password)

                submit_btn2 = page.locator('button[type="submit"]').first
                await submit_btn2.click()

                # Wait for redirect away from /signin
                await page.wait_for_url(
                    lambda url: "/signin" not in url, timeout=25000
                )
                await page.wait_for_timeout(1500)
                await context.storage_state(path=str(self.state_file))
            finally:
                await browser.close()

        return await self.verify_channel(force_login=False)

    async def ensure_authenticated(self) -> dict[str, Any]:
        async with self._auth_lock:
            if not self.credentials_configured():
                raise AparatError(
                    "APARAT_USERNAME / APARAT_PASSWORD are not set in .env."
                )
            if self.state_file.exists():
                try:
                    info = await self.verify_channel(force_login=False)
                    if info.get("authenticated"):
                        return info
                except Exception:
                    pass
            return await self._playwright_login()

    @property
    def defaults_file(self) -> Path:
        return self.data_dir / "channel_defaults.json"

    def _load_all_defaults(self) -> dict[str, Any]:
        if self.defaults_file.exists():
            try:
                return json.loads(self.defaults_file.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    async def get_channel_defaults(self, channel: str | None = None) -> dict[str, Any]:
        uname = (channel or "").strip()
        if not uname:
            ch = await self.ensure_authenticated()
            uname = ch["username"]
        all_defs = self._load_all_defaults()
        entry = all_defs.get(uname, {"sections": [], "footer": ""})
        return {"channel": uname, "sections": entry.get("sections", []), "footer": entry.get("footer", "")}

    async def set_channel_defaults(
        self,
        footer: str = "",
        sections: list[dict[str, Any]] | None = None,
        channel: str | None = None,
    ) -> dict[str, Any]:
        uname = (channel or "").strip()
        if not uname:
            ch = await self.ensure_authenticated()
            uname = ch["username"]
        all_defs = self._load_all_defaults()
        clean_sections: list[dict[str, Any]] = []
        for sec in sections or []:
            if not isinstance(sec, dict):
                continue
            s_out: dict[str, Any] = {}
            if sec.get("heading"):
                s_out["heading"] = normalize_aparat_description(str(sec["heading"]))
            if sec.get("items"):
                s_out["items"] = [normalize_aparat_description(str(it)) for it in sec["items"] if str(it).strip()]
            elif sec.get("text"):
                s_out["text"] = normalize_aparat_description(str(sec["text"]))
            if s_out:
                clean_sections.append(s_out)
        clean_footer = normalize_aparat_description(footer or "")
        all_defs[uname] = {"sections": clean_sections, "footer": clean_footer}
        self.defaults_file.write_text(json.dumps(all_defs, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"saved": True, "channel": uname, "sections": clean_sections, "footer": clean_footer}

    def _prepare_description(
        self,
        description: str | None,
        description_parts: dict[str, Any] | None,
        append_defaults: bool,
        channel_username: str,
    ) -> str | None:
        if description is None and description_parts is None and not append_defaults:
            return None
        base = build_description_from_parts(description_parts) if description_parts is not None else (description or "")
        if append_defaults:
            entry = self._load_all_defaults().get(channel_username, {})
            if entry.get("sections") or entry.get("footer"):
                def_block = build_description_from_parts(
                    {"sections": entry.get("sections", []), "footer": entry.get("footer", "")}
                )
                if def_block:
                    base = f"{base}\n\n{def_block}" if base.strip() else def_block
        final_desc = normalize_aparat_description(base)
        if len(final_desc) > MAX_DESCRIPTION_LENGTH:
            raise AparatError(
                f"Description length ({len(final_desc)} chars) exceeds Aparat maximum ({MAX_DESCRIPTION_LENGTH} chars)."
            )
        return final_desc

    async def verify_channel(self, force_login: bool = True) -> dict[str, Any]:
        if not self.credentials_configured():
            raise AparatError(
                "APARAT_USERNAME / APARAT_PASSWORD are not configured in .env."
            )

        async with self._http(with_cookies=True) as client:
            # 1. Verify authenticated session via upload_config (returns active user/channel id)
            auth_uid = None
            r_auth = await client.get(f"{BASE_URL}/api/fa/v1/video/upload/upload_config")
            if r_auth.status_code == 200:
                j_auth = r_auth.json()
                if isinstance(j_auth, dict) and j_auth.get("data", {}).get("id"):
                    auth_uid = str(j_auth["data"]["id"])

            if not auth_uid and force_login:
                return await self._playwright_login()

            # 2. Fetch profile metadata by channel username or login username
            target_user = self.expected_channel or self.username
            profile_data = None
            for ep in (
                f"{BASE_URL}/api/fa/v1/user/user/information/username/{target_user}",
                f"{BASE_URL}/api/fa/v1/user/user/information/username/{self.username}",
            ):
                r = await client.get(ep)
                if r.status_code == 200:
                    j = r.json()
                    if isinstance(j, dict) and j.get("data"):
                        profile_data = j["data"]
                        break

        if not profile_data and force_login:
            return await self._playwright_login()

        if not profile_data:
            raise AparatError("Could not fetch Aparat channel profile.")

        attrs = profile_data.get("attributes", {})
        uname = attrs.get("username") or self.username
        cname = attrs.get("name") or attrs.get("channel_name") or uname
        cid = str(profile_data.get("id") or attrs.get("userid") or attrs.get("id") or "")
        authenticated = bool(auth_uid) and (not auth_uid or not cid or auth_uid == cid)

        matches_expected = True
        if self.expected_channel:
            matches_expected = self.expected_channel.lower() in (
                uname.lower(),
                cname.lower(),
            )

        return {
            "authenticated": authenticated,
            "channel_name": cname,
            "username": uname,
            "channel_id": cid,
            "channel_url": f"{BASE_URL}/{uname}",
            "matches_expected": matches_expected,
            "verified": authenticated and matches_expected,
        }

    async def list_categories(self) -> list[dict[str, Any]]:
        async with self._http(with_cookies=False) as client:
            r = await client.get(f"{BASE_URL}/api/fa/v1/video/category/list")
            r.raise_for_status()
            data = r.json().get("data", [])
            result = []
            for item in data:
                attrs = item.get("attributes", {})
                result.append(
                    {
                        "id": str(item.get("id") or attrs.get("id", "")),
                        "name": attrs.get("name", ""),
                        "link": attrs.get("link", ""),
                        "video_count": attrs.get("videoCnt", ""),
                    }
                )
            return result

    async def list_my_videos(
        self, limit: int = 50, search_title: str = ""
    ) -> dict[str, Any]:
        channel = await self.ensure_authenticated()
        uname = channel["username"]
        videos: list[dict[str, Any]] = []
        seen_uids: set[str] = set()

        async with self._http(with_cookies=True) as client:
            # 1) Dashboard video list includes drafts & scheduled videos
            r_dash = await client.get(
                f"{BASE_URL}/api/fa/v1/dashboard/video/list",
                params={"limit": min(limit, 100), "sort": "created_date", "sort_order": "desc"},
            )
            if r_dash.status_code == 200:
                for item in r_dash.json().get("data", []):
                    a = item.get("attributes", item)
                    uid = str(a.get("uid") or item.get("uid") or item.get("id") or "")
                    if not uid or uid in seen_uids:
                        continue
                    seen_uids.add(uid)
                    videos.append(
                        {
                            "uid": uid,
                            "title": a.get("title", ""),
                            "status": a.get("status", a.get("process", "")),
                            "url": f"{BASE_URL}/v/{uid}",
                            "duration": a.get("duration", 0),
                            "visit_count": a.get("visit_cnt", 0),
                            "sdate": a.get("sdate", a.get("created_at", "")),
                        }
                    )

            # 2) Public channel video list fallback/merge
            if len(videos) < limit:
                for ep in (
                    f"{BASE_URL}/api/fa/v1/video/video/list/username/{uname}/perpage/{min(limit, 100)}",
                    f"{BASE_URL}/api/fa/v1/video/video/list/username/{uname}",
                ):
                    r = await client.get(ep)
                    if r.status_code == 200:
                        for item in r.json().get("data", []):
                            if item.get("type") != "Video":
                                continue
                            a = item.get("attributes", {})
                            uid = str(a.get("uid") or item.get("id", ""))
                            if not uid or uid in seen_uids:
                                continue
                            seen_uids.add(uid)
                            videos.append(
                                {
                                    "uid": uid,
                                    "title": a.get("title", ""),
                                    "status": a.get("status", "published"),
                                    "url": f"{BASE_URL}/v/{uid}",
                                    "duration": a.get("duration", 0),
                                    "visit_count": a.get("visit_cnt", 0),
                                    "sdate": a.get("sdate", ""),
                                }
                            )
                        break

        videos = videos[:limit]
        matches = []
        if search_title.strip():
            q = search_title.strip().lower()
            matches = [v for v in videos if q in v["title"].lower()]

        return {
            "channel": uname,
            "total_returned": len(videos),
            "duplicate_found": len(matches) > 0,
            "matching_videos": matches,
            "videos": videos,
        }

    async def list_playlists(self) -> list[dict[str, Any]]:
        channel = await self.ensure_authenticated()
        uname = channel["username"]
        playlists: list[dict[str, Any]] = []

        async with self._http(with_cookies=True) as client:
            for ep in (
                f"{BASE_URL}/api/fa/v1/video/playlist/list/username/{uname}",
                f"{BASE_URL}/api/fa/v1/dashboard/playlist/list",
                f"{BASE_URL}/api/fa/v1/video/playlist/user_playlists",
            ):
                r = await client.get(ep)
                if r.status_code == 200:
                    items = r.json().get("data", [])
                    for item in items:
                        a = item.get("attributes", {})
                        pid = str(item.get("id") or a.get("id", ""))
                        playlists.append(
                            {
                                "id": pid,
                                "title": a.get("title", "") or a.get("name", ""),
                                "video_count": a.get("cnt", a.get("video_cnt", 0)),
                                "url": f"{BASE_URL}/playlist/{pid}",
                            }
                        )
                    if playlists:
                        return playlists

        # Playwright fallback on dashboard playlists page
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"]
            )
            context = await browser.new_context(
                storage_state=str(self.state_file), user_agent=BROWSER_UA, locale="fa-IR"
            )
            page = await context.new_page()
            try:
                await page.goto(f"{BASE_URL}/dashboard/myvideos/playlist", wait_until="networkidle", timeout=45000)
                links = await page.locator('a[href*="/playlist/"]').all()
                seen = set()
                for lk in links:
                    href = await lk.get_attribute("href") or ""
                    m = re.search(r"/playlist/(\d+)", href)
                    if m and m.group(1) not in seen:
                        seen.add(m.group(1))
                        txt = (await lk.inner_text()).strip()
                        playlists.append(
                            {
                                "id": m.group(1),
                                "title": txt,
                                "url": f"{BASE_URL}/playlist/{m.group(1)}",
                            }
                        )
            finally:
                await browser.close()
        return playlists

    async def create_playlist(self, title: str, description: str = "") -> dict[str, Any]:
        await self.ensure_authenticated()
        async with self._http(with_cookies=True) as client:
            r = await client.post(
                f"{BASE_URL}/api/fa/v1/video/playlist/create",
                json={"title": title, "description": description},
            )
            if r.status_code in (200, 201):
                j = r.json()
                data = j.get("data", {})
                pid = str(data.get("id") or "")
                if pid:
                    return {
                        "created": True,
                        "id": pid,
                        "title": title,
                        "url": f"{BASE_URL}/playlist/{pid}",
                    }

        # Playwright fallback
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"]
            )
            context = await browser.new_context(
                storage_state=str(self.state_file), user_agent=BROWSER_UA, locale="fa-IR"
            )
            page = await context.new_page()
            try:
                await page.goto(f"{BASE_URL}/dashboard/myvideos/playlist", wait_until="networkidle", timeout=45000)
                create_btn = page.locator("button:has-text('ایجاد'), button:has-text('جدید'), button:has-text('ساخت')").first
                if await create_btn.count() == 0:
                    raise AparatError(
                        "Aparat playlist creation button not found in /dashboard/myvideos/playlist and API returned non-2xx."
                    )
                await create_btn.click(timeout=15000)
                inp = page.locator('input[type="text"]').first
                await inp.fill(title)
                if description:
                    ta = page.locator("textarea").first
                    if await ta.count() > 0:
                        await ta.fill(description)
                save_btn = page.locator('button[type="submit"], button:has-text("ثبت"), button:has-text("ایجاد")').last
                await save_btn.click()
                await page.wait_for_timeout(2000)
                await context.storage_state(path=str(self.state_file))
            finally:
                await browser.close()

        pls = await self.list_playlists()
        matched = [pl for pl in pls if pl.get("title") == title]
        return matched[0] if matched else {"created": True, "title": title}

    async def _resolve_file(self, path_or_url: str, prefix: str) -> tuple[Path, bool]:
        """Return (local_path, is_temp_download)."""
        if path_or_url.startswith(("http://", "https://")):
            url = path_or_url
            # Normalize Google Drive share links to direct download URL
            m_gd = re.search(r"drive\.google\.com/(?:file/d/|open\?id=)([a-zA-Z0-9_-]+)", url)
            if m_gd:
                url = f"https://drive.usercontent.google.com/download?id={m_gd.group(1)}&export=download&confirm=t"

            parsed = urlparse(url)
            ext = Path(parsed.path).suffix
            if not ext or len(ext) > 6:
                ext = ".mp4" if prefix == "vid" else ".jpg"
            dest = self.tmp_dir / f"{prefix}_{uuid.uuid4().hex}{ext}"
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(300.0, connect=20.0),
                follow_redirects=True,
                headers={"User-Agent": BROWSER_UA},
            ) as c:
                async with c.stream("GET", url) as r:
                    r.raise_for_status()
                    ctype = (r.headers.get("content-type") or "").lower()
                    if any(bad in ctype for bad in ("text/html", "text/plain", "application/json")):
                        raise AparatError(
                            f"Download URL returned '{ctype}' instead of a media file (if using Google Drive, ensure 'Anyone with the link' sharing is enabled): {path_or_url}"
                        )
                    with dest.open("wb") as f:
                        async for chunk in r.aiter_bytes(1024 * 1024):
                            f.write(chunk)

            if not dest.exists() or dest.stat().st_size < 128:
                size = dest.stat().st_size if dest.exists() else 0
                dest.unlink(missing_ok=True)
                raise AparatError(f"Downloaded file is empty or too small ({size} bytes): {path_or_url}")

            head = dest.read_bytes()[:256].lstrip().lower()
            if head.startswith((b"<!doctype", b"<html", b"<head", b"{")):
                dest.unlink(missing_ok=True)
                raise AparatError(
                    f"Downloaded content is HTML/JSON instead of a valid media file (check permissions/direct URL): {path_or_url}"
                )
            return dest, True

        p = Path(path_or_url)
        if not p.exists() or not p.is_file():
            raise AparatError(f"File not found on server: {path_or_url}")
        return p, False

    async def upload_video(
        self,
        file_path_or_url: str,
        title: str,
        description: str = "",
        tags: list[str] | str = "",
        category_id: str | int = "3",
        playlist_id: str | None = None,
        cover_path_or_url: str | None = None,
        status: str = "draft",
        description_parts: dict[str, Any] | None = None,
        append_defaults: bool = False,
    ) -> dict[str, Any]:
        channel_before = await self.ensure_authenticated()
        if not channel_before.get("verified"):
            raise AparatError(f"Channel verification failed before upload: {channel_before}")

        final_desc = self._prepare_description(
            description=description,
            description_parts=description_parts,
            append_defaults=append_defaults,
            channel_username=channel_before["username"],
        ) or ""

        video_path, vid_is_temp = await self._resolve_file(file_path_or_url, "vid")
        cover_path = None
        cov_is_temp = False
        if cover_path_or_url:
            cover_path, cov_is_temp = await self._resolve_file(cover_path_or_url, "cov")

        if isinstance(tags, list):
            tag_list = [t.strip() for t in tags if t.strip()]
        else:
            tag_list = [t.strip() for t in re.split(r"[,،\-]+", tags or "") if t.strip()]

        # Resolve category name for React dropdown if numeric id provided
        cat_name = ""
        try:
            cats = await self.list_categories()
            for ct in cats:
                if str(ct["id"]) == str(category_id):
                    cat_name = ct["name"]
                    break
        except Exception:
            pass

        uid = ""
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(
                    headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"]
                )
                context = await browser.new_context(
                    storage_state=str(self.state_file), user_agent=BROWSER_UA, locale="fa-IR"
                )
                page = await context.new_page()
                captured_uid: list[str] = []
                captured_errors: list[str] = []

                async def on_response(resp):
                    if "aparat.com/api/" in resp.url:
                        try:
                            txt_r = await resp.text()
                            if resp.status in (200, 201):
                                m = re.search(r'"uid"\s*:\s*"([a-zA-Z0-9]+)"', txt_r)
                                if m:
                                    captured_uid.append(m.group(1))
                            elif resp.status >= 400:
                                captured_errors.append(f"{resp.status} {resp.url}: {txt_r[:200]}")
                        except Exception:
                            pass

                page.on("response", on_response)
                try:
                    await page.goto(f"{BASE_URL}/reactupload", wait_until="networkidle", timeout=60000)
                    await page.wait_for_timeout(1500)

                    # Attach video file to the dropzone file input (nth(1))
                    file_inputs = page.locator('input[type="file"]')
                    idx = 1 if await file_inputs.count() > 1 else 0
                    await file_inputs.nth(idx).set_input_files(str(video_path))

                    # Wait until Aparat reveals #video-title, then wait up to 180s for background upload to finish
                    await page.locator("#video-title").wait_for(state="visible", timeout=120000)
                    for _ in range(360):
                        body_txt = await page.locator("body").inner_text()
                        if ("در حال بارگذاری" not in body_txt) and ("درحال بارگذاری" not in body_txt):
                            break
                        await page.wait_for_timeout(500)
                    await page.wait_for_timeout(500)

                    # Title
                    await page.locator("#video-title").fill(title)

                    # Description (normalized plain text)
                    if final_desc:
                        await page.locator("#video-description").fill(final_desc)

                    # Category dropdown (#FField_category)
                    if cat_name:
                        try:
                            cat_el = page.locator("#FField_category")
                            await cat_el.scroll_into_view_if_needed()
                            await cat_el.click()
                            await page.wait_for_timeout(500)
                            cat_opt = page.locator(f'#FField_category li.selectbox-item:has-text("{cat_name}")').first
                            if await cat_opt.count() > 0:
                                await cat_opt.click()
                                await page.wait_for_timeout(300)
                            await page.keyboard.press("Escape")
                            await page.locator("#video-title").click()
                            await page.wait_for_timeout(250)
                        except Exception:
                            await page.keyboard.press("Escape")

                    # Tags (#FField_tags, minimum 3 unique tags in Aparat)
                    effective_tags: list[str] = []
                    for t in tag_list:
                        t_clean = t.strip()
                        if t_clean and t_clean not in effective_tags:
                            effective_tags.append(t_clean)
                    for fb in ["آموزش", "ویدیو", "زبان", "معرفی", "فرهنگ"]:
                        if len(effective_tags) >= 3:
                            break
                        if fb not in effective_tags:
                            effective_tags.append(fb)

                    selected_tag_texts: set[str] = set()
                    for t in effective_tags[:8]:
                        if len(selected_tag_texts) >= 5:
                            break
                        tags_field = page.locator("#FField_tags")
                        await tags_field.scroll_into_view_if_needed()
                        inp = page.locator('#FField_tags input[name="searchbar"]').first
                        if await inp.count() == 0 or not await inp.is_visible():
                            trig = page.locator("#FField_tags .selectbox-trigger").first
                            await trig.scroll_into_view_if_needed()
                            await trig.click()
                            try:
                                await inp.wait_for(state="visible", timeout=10000)
                            except Exception:
                                await tags_field.click()
                                await inp.wait_for(state="visible", timeout=10000)
                        await inp.scroll_into_view_if_needed()
                        await inp.click(timeout=60000)
                        await inp.fill("")
                        await inp.press_sequentially(t, delay=35)
                        await page.wait_for_timeout(750)

                        opts = page.locator("#FField_tags li.selectbox-item")
                        opt_count = await opts.count()
                        picked = False
                        # 1) Prefer exact match not already selected
                        for oi in range(min(opt_count, 10)):
                            o_el = opts.nth(oi)
                            o_txt = (await o_el.inner_text()).strip()
                            if o_txt == t and o_txt not in selected_tag_texts:
                                await o_el.click()
                                selected_tag_texts.add(o_txt)
                                picked = True
                                break
                        # 2) Otherwise click add-item-btn for custom tag if available
                        if not picked:
                            add_btn = page.locator('#FField_tags button.add-item-btn, #FField_tags button[aria-label="add"]').first
                            if await add_btn.count() > 0 and await add_btn.is_visible():
                                await add_btn.click()
                                selected_tag_texts.add(t)
                                picked = True
                        # 3) Fallback: first unselected suggestion
                        if not picked:
                            for oi in range(min(opt_count, 10)):
                                o_el = opts.nth(oi)
                                o_txt = (await o_el.inner_text()).strip()
                                if o_txt and o_txt not in selected_tag_texts:
                                    await o_el.click()
                                    selected_tag_texts.add(o_txt)
                                    picked = True
                                    break
                        await page.wait_for_timeout(300)

                    await page.keyboard.press("Escape")
                    await page.wait_for_timeout(300)

                    # Optional cover image
                    if cover_path:
                        try:
                            cov_btn = page.locator('button:has-text("بارگذاری تصویر")').first
                            if await cov_btn.count() > 0:
                                await cov_btn.scroll_into_view_if_needed()
                                async with page.expect_file_chooser() as fc_cov:
                                    await cov_btn.click()
                                await (await fc_cov.value).set_files(str(cover_path))
                                await page.wait_for_timeout(1500)
                        except Exception:
                            pass

                    # Publish/Save button
                    st_lower = (status or "draft").strip().lower()
                    if st_lower in ("draft", "پیشنویس", "پیش‌نویس", "private", "خصوصی"):
                        pub_mode = page.locator('text="انتشار در همین لحظه"').first
                        if await pub_mode.count() > 0:
                            await pub_mode.click()
                            await page.wait_for_timeout(400)
                            draft_opt = page.locator('li.selectbox-item:has-text("ذخیره و عدم انتشار"), li.selectbox-item:has-text("پیش‌نویس")').first
                            if await draft_opt.count() > 0:
                                await draft_opt.click()
                                await page.wait_for_timeout(400)
                            else:
                                await page.keyboard.press("Escape")
                                await page.wait_for_timeout(300)

                    await page.keyboard.press("Escape")
                    submit_btn = page.locator('button[type="submit"]:has-text("انتشار"), button[type="submit"]:has-text("ذخیره")').first

                    # Wait until video file upload finishes (button enabled & no active upload %)
                    for _ in range(360):
                        disabled = await submit_btn.is_disabled()
                        aria_dis = (await submit_btn.get_attribute("aria-disabled")) == "true"
                        body_txt = await page.locator("body").inner_text()
                        uploading = ("در حال بارگذاری" in body_txt) or ("درحال بارگذاری" in body_txt)
                        if not disabled and not aria_dis and not uploading:
                            break
                        await page.wait_for_timeout(500)

                    await submit_btn.click()

                    # Poll up to 25s for UID from API response or URL redirect
                    for _ in range(50):
                        if captured_uid:
                            uid = captured_uid[-1]
                            break
                        m_url = re.search(r"/v/([a-zA-Z0-9]+)", page.url)
                        if m_url:
                            uid = m_url.group(1)
                            break
                        await page.wait_for_timeout(500)

                    await context.storage_state(path=str(self.state_file))

                    if not uid:
                        alerts = []
                        try:
                            alerts = await page.eval_on_selector_all(
                                '[role="alert"], .toast, [class*="error"], [class*="alert"]',
                                "els => els.map(e => e.innerText.trim()).filter(Boolean).slice(0, 5)",
                            )
                        except Exception:
                            pass
                        vid_sz = video_path.stat().st_size if video_path.exists() else 0
                        cov_sz = cover_path.stat().st_size if (cover_path and cover_path.exists()) else 0
                        err_detail = "; ".join(captured_errors[-3:]) if captured_errors else "No UID returned by Aparat upload/submit API."
                        raise AparatError(
                            f"Video upload failed (empty UID). video_bytes={vid_sz}, cover_bytes={cov_sz}, page_url={page.url}, alerts={alerts}, api_errors={err_detail}"
                        )
                finally:
                    await browser.close()

            channel_after = await self.verify_channel(force_login=False)
            embeds = build_embed_codes(uid) if uid else {"embed_iframe": "", "embed_script": ""}
            return {
                "uid": uid,
                "url": f"{BASE_URL}/v/{uid}" if uid else "",
                "status": status,
                "description": final_desc,
                "description_length": len(final_desc),
                "category_id": str(category_id),
                "playlist_id": playlist_id,
                "channel_before": channel_before,
                "channel_after": channel_after,
                **embeds,
            }
        finally:
            if vid_is_temp and video_path.exists():
                video_path.unlink(missing_ok=True)
            if cov_is_temp and cover_path and cover_path.exists():
                cover_path.unlink(missing_ok=True)

    async def get_video_status(self, uid: str) -> dict[str, Any]:
        async with self._http(with_cookies=True) as client:
            r = await client.get(
                f"{BASE_URL}/api/fa/v1/video/video/show/videohash/{uid}",
                params={"pr": "1", "mf": "1"},
            )
            if r.status_code != 200:
                return {"uid": uid, "http_status": r.status_code, "found": False}
            j = r.json()
            data = j.get("data", {})
            attrs = data.get("attributes", {})
            embeds = build_embed_codes(uid)
            return {
                "uid": uid,
                "found": bool(data),
                "title": attrs.get("title", ""),
                "description": attrs.get("description", ""),
                "process": attrs.get("process", attrs.get("status", "")),
                "duration": attrs.get("duration", 0),
                "cover_url": attrs.get("big_poster") or attrs.get("medium_poster") or attrs.get("small_poster") or "",
                "url": f"{BASE_URL}/v/{uid}",
                **embeds,
            }

    async def delete_video(self, uid: str) -> dict[str, Any]:
        await self.ensure_authenticated()
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"]
            )
            context = await browser.new_context(
                storage_state=str(self.state_file),
                user_agent=BROWSER_UA,
                locale="fa-IR",
                viewport={"width": 1366, "height": 900},
            )
            page = await context.new_page()
            try:
                await page.goto(f"{BASE_URL}/dashboard/myvideos", wait_until="networkidle", timeout=45000)
                await page.wait_for_timeout(1500)
                link = page.locator(f'a[href*="{uid}"]').first
                if await link.count() == 0:
                    return {"uid": uid, "deleted": False, "reason": "Video not found in /dashboard/myvideos"}

                await link.hover(force=True)
                await page.wait_for_timeout(300)

                more_btn = link.locator("..").locator('button[aria-label="گزینه‌های بیشتر"]').first
                if await more_btn.count() == 0:
                    more_btn = page.locator('button[aria-label="گزینه‌های بیشتر"]').first
                await more_btn.click()
                await page.wait_for_timeout(600)

                del_opt = page.locator(':text("حذف ویدیو")').first
                if await del_opt.count() == 0:
                    return {"uid": uid, "deleted": False, "reason": "Delete menu option not found"}
                await del_opt.click()
                await page.wait_for_timeout(800)

                confirm = page.locator('button:has-text("حذف ویدیو")').last
                await confirm.click()
                await page.wait_for_timeout(3000)

                remaining = await page.locator(f'a[href*="{uid}"]').count()
                return {"uid": uid, "deleted": remaining == 0, "method": "playwright"}
            finally:
                await browser.close()

    async def update_video(
        self,
        uid: str,
        status: str | None = None,
        title: str | None = None,
        description: str | None = None,
        description_parts: dict[str, Any] | None = None,
        append_defaults: bool = False,
    ) -> dict[str, Any]:
        channel = await self.ensure_authenticated()
        if not channel.get("verified"):
            raise AparatError(f"Channel verification failed: {channel}")

        final_desc = self._prepare_description(
            description=description,
            description_parts=description_parts,
            append_defaults=append_defaults,
            channel_username=channel["username"],
        )

        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"]
            )
            context = await browser.new_context(
                storage_state=str(self.state_file),
                user_agent=BROWSER_UA,
                locale="fa-IR",
                viewport={"width": 1366, "height": 900},
            )
            page = await context.new_page()
            try:
                await page.goto(
                    f"{BASE_URL}/dashboard/video/detail?v={uid}",
                    wait_until="networkidle",
                    timeout=45000,
                )
                await page.wait_for_timeout(1500)

                if await page.locator("#FField_publishState").count() == 0 and await page.locator("#FField_title").count() == 0:
                    raise AparatError(f"Video {uid} not found or edit page failed to load (url={page.url})")

                save_api_responses: list[tuple[int, str, str]] = []

                async def on_edit_resp(resp):
                    if "aparat.com/api/" in resp.url and resp.request.method in ("POST", "PUT", "PATCH"):
                        try:
                            save_api_responses.append((resp.status, resp.url, (await resp.text())[:300]))
                        except Exception:
                            save_api_responses.append((resp.status, resp.url, ""))

                page.on("response", on_edit_resp)

                changed_any = False
                if title is not None:
                    t_inp = page.locator("#FField_title").first
                    await t_inp.scroll_into_view_if_needed()
                    cur_t = await t_inp.input_value()
                    if cur_t != title:
                        changed_any = True
                        await t_inp.click()
                        await t_inp.fill(title)
                        await t_inp.type(" ")
                        await t_inp.press("Backspace")
                        await t_inp.press("Tab")
                        await page.wait_for_timeout(250)

                if final_desc is not None:
                    d_inp = page.locator("#FField_descr").first
                    await d_inp.scroll_into_view_if_needed()
                    cur_d = await d_inp.input_value()
                    if cur_d != final_desc:
                        changed_any = True
                        await d_inp.click()
                        await d_inp.fill(final_desc)
                        await d_inp.type(" ")
                        await d_inp.press("Backspace")
                        await d_inp.press("Tab")
                        await page.wait_for_timeout(300)

                target_label = None
                if status is not None:
                    st_lower = status.strip().lower()
                    if st_lower in ("public", "published", "عمومی", "انتشار", "انتشار عمومی"):
                        target_label = "انتشار عمومی"
                    elif st_lower in ("draft", "private", "پیشنویس", "پیش‌نویس", "خصوصی", "عدم انتشار"):
                        target_label = "ذخیره و عدم انتشار"
                    else:
                        raise AparatError(f"Unsupported status '{status}'. Use 'public' or 'draft'.")

                    ps = page.locator("#FField_publishState").first
                    await ps.scroll_into_view_if_needed()
                    current_val = (await ps.get_attribute("value") or "").strip()
                    if current_val != target_label:
                        await ps.click()
                        await page.wait_for_timeout(500)
                        opt = page.locator(f'.text-wrapper:has-text("{target_label}")').first
                        if await opt.count() == 0:
                            opt = page.locator(f':text("{target_label}")').first
                        if await opt.count() == 0:
                            raise AparatError(f"Status option '{target_label}' not found on edit page.")
                        await opt.click()
                        await page.wait_for_timeout(400)

                pre_state = ""
                if await page.locator("#FField_publishState").count() > 0:
                    try:
                        pre_state = (await page.locator("#FField_publishState").first.get_attribute("value", timeout=3000) or "").strip()
                    except Exception:
                        pass

                if target_label is not None and pre_state != target_label:
                    changed_any = True

                save_btn = page.locator('button:has-text("ثبت تغییرات")').first
                await save_btn.scroll_into_view_if_needed()
                cls = await save_btn.get_attribute("class") or ""
                is_disabled = (await save_btn.is_disabled()) or ("disabled" in cls.split())
                if is_disabled and changed_any:
                    raise AparatError(
                        "Save button (ثبت تغییرات) remained disabled after editing fields; changes were not submitted."
                    )
                if not is_disabled:
                    save_api_responses.clear()
                    await save_btn.click()
                    for _ in range(20):
                        if save_api_responses:
                            break
                        await page.wait_for_timeout(500)
                    await page.wait_for_timeout(1000)
                    bad_resps = [r for r in save_api_responses if r[0] >= 400]
                    if bad_resps:
                        raise AparatError(f"Aparat rejected edit save: {bad_resps[0]}")

                final_state = target_label or pre_state
                if await page.locator("#FField_publishState").count() > 0:
                    try:
                        final_state = (await page.locator("#FField_publishState").first.get_attribute("value", timeout=3000) or final_state).strip()
                    except Exception:
                        pass
                await context.storage_state(path=str(self.state_file))
            finally:
                await browser.close()

        info = await self.get_video_status(uid)
        return {
            "updated": True,
            "uid": uid,
            "status": "public" if final_state == "انتشار عمومی" else ("draft" if "عدم انتشار" in final_state else final_state),
            "aparat_publish_state": final_state,
            "url": f"{BASE_URL}/v/{uid}",
            "cover_url": info.get("cover_url", ""),
            "process": info.get("process", ""),
            "title": info.get("title", ""),
            "description": info.get("description", ""),
            "description_length": len(info.get("description", "")),
            "embed_iframe": info.get("embed_iframe", ""),
            "embed_script": info.get("embed_script", ""),
            "channel": channel,
        }

    async def publish_video(self, uid: str) -> dict[str, Any]:
        return await self.update_video(uid=uid, status="public")
