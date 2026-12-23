"""The page shown while a refresh runs must go back by a relative address, so it works at the dashboard's own /<slug>/ and behind the client portal."""
import re
import sys
from pathlib import Path
from urllib.parse import urljoin

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import main  # noqa: E402


def test_the_refresh_page_goes_back_to_the_dashboard_on_either_address():
    html = main.refresh_page().decode()
    url = re.search(r'http-equiv="refresh" content="\d+;url=([^"]+)"', html).group(1)
    link = re.search(r'<a href="([^"]+)"', html).group(1)
    assert url == link and not url.startswith("/") and "://" not in url
    # where the refresh is asked for -> where the reader ends up
    assert urljoin("https://adsdashboard.up.railway.app/soteri/api/rebuild", url).startswith("https://adsdashboard.up.railway.app/soteri/")
    assert urljoin("https://adsdashboard.up.railway.app/soteri/api/rebuild", url).split("?")[0] == "https://adsdashboard.up.railway.app/soteri/"
    assert urljoin("https://intelligence.position2.com/soteriskin/agents/ad-previews/dashboard/api/rebuild", url).split("?")[0] == \
        "https://intelligence.position2.com/soteriskin/agents/ad-previews/dashboard/"
