import json
import re
import threading
import urllib.request
import webbrowser
from config import GAME_VERSION, GITHUB_REPO, IS_WEB


def _parse_version(tag: str) -> tuple[int, ...]:
    """Convert version tags like 'v1.2.3' into a comparable integer tuple."""
    nums = re.findall(r"\d+", tag or "")
    return tuple(int(n) for n in nums) if nums else (0,)


class UpdateChecker:
    """Checks the latest GitHub release in a background thread without blocking gameplay."""

    def __init__(self, current_version: str = GAME_VERSION, repo: str = GITHUB_REPO):
        self.current_version = current_version
        self.repo = repo
        self.available = False
        self.latest_version = ""
        self.download_url = f"https://github.com/{repo}/releases/latest"
        self.status = "up_to_date" if IS_WEB else "checking"
        if not IS_WEB:
            self._start_check()

    def _start_check(self):
        thread = threading.Thread(target=self._fetch_release, daemon=True)
        thread.start()

    def _fetch_release(self):
        api_url = f"https://api.github.com/repos/{self.repo}/releases/latest"
        req = urllib.request.Request(
            api_url,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"PRAESCIO/{self.current_version}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=4) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            tag = str(data.get("tag_name") or "").strip()
            html_url = str(data.get("html_url") or self.download_url)
            if tag and _parse_version(tag) > _parse_version(self.current_version):
                self.available = True
                self.latest_version = tag.lstrip("vV")
                self.download_url = html_url
                self.status = "outdated"
            else:
                self.status = "up_to_date"
        except Exception:
            self.status = "unavailable"

    def open_download(self):
        try:
            webbrowser.open(self.download_url)
        except Exception:
            pass
