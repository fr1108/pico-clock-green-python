"""Defaults. Override any of these in config.py; see config_example.py."""
WIFI_NAME = ""
WIFI_PASSWORD = ""
HOSTNAME = "ledbox"

LOCATION = "London"
NEWS_FEEDS = (("BBC News", "https://feeds.bbci.co.uk/news/rss.xml"),)
HEADLINES_PER_FEED = 10
REFRESH_MINUTES = 15

ROTATION = ("clock", "weather", "news", "message")
CLOCK_SECONDS = 15
HEADLINES_PER_TURN = 3
HOUR_24 = True
SCROLL_SPEED = 30  # pixels a second

try:
    from config import *
except ImportError:
    pass
