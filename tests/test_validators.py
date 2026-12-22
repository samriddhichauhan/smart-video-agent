import pytest

from core.exceptions import InvalidURLError
from utils.validators import extract_video_id, is_youtube_url, normalize_youtube_url

VID = "dQw4w9WgXcQ"


@pytest.mark.parametrize("url", [
    f"https://www.youtube.com/watch?v={VID}",
    f"http://youtube.com/watch?v={VID}",
    f"https://m.youtube.com/watch?v={VID}&t=42s",
    f"https://www.youtube.com/watch?v={VID}&list=PL123&index=2",
    f"https://youtu.be/{VID}",
    f"https://youtu.be/{VID}?si=abcdef",
    f"https://www.youtube.com/shorts/{VID}",
    f"https://www.youtube.com/embed/{VID}",
    f"https://www.youtube.com/live/{VID}",
    f"https://music.youtube.com/watch?v={VID}",
    f"  https://youtu.be/{VID}  ",
])
def test_valid_urls(url):
    assert extract_video_id(url) == VID
    assert normalize_youtube_url(url) == f"https://www.youtube.com/watch?v={VID}"
    assert is_youtube_url(url)


@pytest.mark.parametrize("url", [
    "",
    "   ",
    None,
    "not a url",
    f"youtube.com/watch?v={VID}",               # no scheme
    f"ftp://youtube.com/watch?v={VID}",
    "javascript:alert(1)",
    f"file:///C:/Windows/{VID}",
    r"C:\Users\someone\secret.wav",              # local paths are not URLs
    f"https://vimeo.com/{VID}",
    f"https://youtube.com.evil.com/watch?v={VID}",  # look-alike host
    f"https://evilyoutube.com/watch?v={VID}",
    "https://www.youtube.com/playlist?list=PL1234567890",
    "https://www.youtube.com/@somechannel",
    "https://www.youtube.com/watch?v=short",
    "https://www.youtube.com/watch?v=bad$chars!!",
    "https://youtu.be/",
    "https://www.youtube.com/watch?v=" + VID + "x",  # 12 chars
    "https://youtu.be/" + "a" * 3000,
])
def test_invalid_urls(url):
    with pytest.raises(InvalidURLError):
        extract_video_id(url)
    assert not is_youtube_url(url)
