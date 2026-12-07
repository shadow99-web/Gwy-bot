"""
Central place for every emoji the bot uses.
Never leave a value empty.
"""


class Emoji(str):
    """Empty string = nothing is shown. When set, it adds a space after itself in text."""

    def __format__(self, spec):
        return f"{str(self)} " if self else ""


# ── Giveaway embed ──────────────────────────────────────────────
GIVEAWAY = Emoji("<:Giveaway:1579100131435872398>")
PRIZE = Emoji("<:Prize:1579096499021684757>")
HOST = Emoji("<:Host:1579096519083167847>")
TIME = Emoji("<:Time:1579096509541257307>")
WINNER = Emoji("<:Winner:1579100143330795711>")
PARTICIPANTS = Emoji("<:Participants:1579096514385543318>")
CHANNEL = Emoji("<:Channel:1579100150092013699>")
REQUIREMENTS = Emoji("<:Requirements:1579096504273215498>")
BONUS = Emoji("<:Bonus:1579096534434189332>")

# ── Buttons ─────────────────────────────────────────────────────
ENTER = Emoji("<:Entry:1579096530969690163>")
LEAVE = Emoji("<:Leave:1579096553937829950>")
END = Emoji("<:End:1579100136179769416>")
REROLL = Emoji("<:Reroll:1579096526930845697>")
EDIT = Emoji("<:Edit:1579096523118219344>")
EXTEND = Emoji("<:Extend:1579100139883339887>")
DELETE = Emoji("<:Delete:1579096495230161068>")
LIST = Emoji("<:List:1579096569636986920>")
ARROW_LEFT = Emoji("<:Left:157909658883575779368>")
ARROW_RIGHT = Emoji("<:Right:157909658888982237254>")

# ── Status / feedback ───────────────────────────────────────────
SUCCESS = Emoji("<:Success:1579096549105991832>")
ERROR = Emoji("<:Error:1579096545003835392>")
WARNING = Emoji("<:Warn:1579096489433636946>")
INFO = Emoji("<:Info:1579096538398073042>")
ON = Emoji("<:On:157909658879624745120>")
OFF = Emoji("<:Off:157909658876172968026>")

# ── Settings / moderation ───────────────────────────────────────
SETTINGS = Emoji("<:Settings:1579096566302777404>")
ROLE = Emoji("<:Role:1579096561948954744>")
PING = Emoji("<:Ping:1579096557742194828>")
BAN = Emoji("<:Ban:1579096574770810951>")

# ── Extra icons used by the help menu ──────────────────────────
# (Footers and dropdown placeholders can't show custom emojis, so those stay text-only.)
ZIPPY = Emoji("<:Zippy:1579491314150670478>")
SPARKLE = Emoji("<:Sparkle:1579491310128074854>")
SERVERS = Emoji("<:Servers:1579491306307325994>")
LATENCY = Emoji("<:Latency:1579491302129537044>")
KEY = Emoji("<:Key:1579491296328810558>")
BOOK = Emoji("<:Book:1579491292122194032>")
BULB = Emoji("<:Bulb:1579491287780954192>")
SLASH = Emoji("<:Slash:1579491283909476464>")
ALIAS = Emoji("<:Alias:1579491280306835607>")
NOTE = Emoji("<:Note:1579491275407622346>")
