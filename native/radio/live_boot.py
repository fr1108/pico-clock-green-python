# Copied to the clock as boot.py. If the watchdog cut a live session short, carry on with it. Otherwise do nothing.
try:
    import live

    live.again()
except Exception as e:
    print("live:", e)
