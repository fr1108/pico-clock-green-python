# Copy this file to config.py and fill it in. Every line is optional;
# ledbox/settings.py lists everything you can change.

# Needs a Pico W or Pico 2 W, on a 2.4 GHz network. Leave out on a plain Pico.
WIFI_NAME = "your network"
WIFI_PASSWORD = "your password"

LOCATION = "London"

# (name to show, RSS or Atom address)
NEWS_FEEDS = (
    ("BBC News", "https://feeds.bbci.co.uk/news/rss.xml"),
    # ("BBC Tech", "https://feeds.bbci.co.uk/news/technology/rss.xml"),
)

# Pixels a second. Lower is slower.
SCROLL_SPEED = 12

# What to visit between turns of the clock. Any of: clock, art, dark, weather, news, message, story, timer
ROTATION = ("clock", "art", "weather", "dark", "news", "art", "message", "story")
