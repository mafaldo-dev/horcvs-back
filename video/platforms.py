from urllib.parse import urlparse

PLATFORMS = {
    "youtube": ("youtube.com", "youtu.be"),
    "twitch": ("twitch.tv",),
    "kick": ("kick.com",),
    "zoom": ("zoom.us",),
}

def detect_platform(url: str) -> str | None:
    host = (urlparse(url.strip()).hostname or "").lower()
    for name, domains in PLATFORMS.items():
        if any(host == d or host.endswith("." + d) for d in domains):
            return name
    return None

def platform_options(platform: str, password: str | None = None) -> dict:
    if platform == "youtube":
        return {}  # mantém o que já funciona

    opts = {
        "format": "bv*+ba/b", 
        "noplaylist": True,
        "concurrent_fragment_downloads": 8,
    }
    if platform == "zoom" and password:
        opts["videopassword"] = password
    return opts