"""Defaults. Override any of these in config.py; see config_example.py."""
WIFI_NAME = ""
WIFI_PASSWORD = ""
HOSTNAME = "ledbox"

LOCATION = "London"
NEWS_FEEDS = (("BBC News", "https://feeds.bbci.co.uk/news/rss.xml"),)
HEADLINES_PER_FEED = 10
REFRESH_MINUTES = 15

# The clock comes back between each of the others, if it's here at all.
ROTATION = ("clock", "art", "weather", "dark", "news", "art", "message", "story")
CLOCK_SECONDS = 120  # then until just after the minute changes
ART_SECONDS = 30  # each picture, including the time at both ends
DARK_SECONDS = 30  # longer if someone is playing with it
GHOST_WORDS = "I see you"  # hidden for cameras to find, until you send it some of your own
HEADLINES_PER_TURN = 1
STORY_SECONDS = 30  # per turn; it stops at the end of a sentence
HOUR_24 = True
# Where new versions come from. Set UPDATE_REPO to "" to turn updates off.
UPDATE_REPO = "fr1108/pico-clock-green-python"
UPDATE_BRANCH = "main"

SCROLL_SPEED = 12  # pixels a second; also sets the pace of the thinking view

try:
    from config import *
except ImportError:
    pass
