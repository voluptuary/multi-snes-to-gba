"""Original 240x160 artwork. All coordinates are native GBA pixels."""
from math import atan2, pi
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont


def lettering(pen, x, y, words, size, color, shadow=0):
    font = ImageFont.truetype("DejaVuSans-Bold.ttf", size)
    if shadow:
        pen.text((x+1, y+1), words, font=font, fill="#241433", anchor="mm",
                 stroke_width=shadow, stroke_fill="#241433")
    pen.text((x, y), words, font=font, fill=color, anchor="mm")


def cartridge(game):
    cart = Image.new("RGBA", (98, 64))
    d = ImageDraw.Draw(cart)
    d.rounded_rectangle((0, 1, 97, 63), 3, "#504661", "#241831")
    d.rounded_rectangle((1, 2, 95, 61), 2, "#a5a0b5", "#dad6df")
    for x in (2, 82):
        for y in range(13, 54, 10):
            d.line((x, y, x+12, y), "#635976")
            d.line((x, y+1, x+12, y+1), "#cac7d6")
        d.ellipse((x+4, 55, x+8, 59), "#473e50")
        d.rectangle((x+5, 56, x+7, 57), "#eed192")
    for x in (15, 79):
        d.rectangle((x, 0, x+2, 61), "#8f889f")
        d.line((x, 0, x, 61), "#e4e1e9")
        d.line((x+3, 1, x+3, 61), "#706780")
    d.rounded_rectangle((19, 35, 78, 63), 3, "#aaa5bb", "#dfdbe7")
    d.rectangle((21, 36, 76, 62), "#a7a1b5")
    d.line((21, 36, 76, 36), "#756e87")
    for y in range(37, 54):
        n = 100 + (y-37)*4
        d.line((40, y, 57, y), (n, n-5, n+15))
    d.polygon([(45, 56), (52, 56), (48, 59)], "#736781")
    d.rounded_rectangle((19, 0, 78, 29), 2, "#181426", "#665979")
    # Two sunburst labels: a ruby planet and a gold supernova.
    colors = ("#582b83", "#e54d78", "#ffa549") if not game else ("#33277e", "#18ae99", "#ef518b")
    for y in range(2, 26):
        for x in range(27, 67):
            sector = int((pi+atan2(y-13, x-47))*5)
            d.point((x,y), colors[sector % 3])
    d.ellipse((37, 3, 56, 23), "#bc2847" if not game else "#df802d", "#fff3a3")
    d.arc((39, 5, 54, 21), 195, 305, "#ffd885", 2)
    lettering(d, 47, 13, "EarthBound", 6, "#fff19d", 1)
    d.rectangle((20, 3, 25, 4), "#ff5256")
    d.rectangle((21, 20, 24, 23), "#fff8df")
    d.line((68, 24, 76, 24), "#ed384f", 2)
    for j in range(3):
        d.line((69, 13+j*2, 75, 7+j*2), "#6f667b")
    return cart


@lru_cache(None)
def shell(game):
    image = cartridge(game).resize((132,86), Image.Resampling.NEAREST)
    d = ImageDraw.Draw(image)
    d.rectangle((32, 12, 92, 23), "#30142b")
    lettering(d,62,17,"EarthBound",9,"#ffdc69")
    d.rectangle((28, 24, 103, 36), "#161329")
    subtitle = "BEGINNINGS" if not game else "Giygas Strikes Back"
    lettering(d,66,30,subtitle,8 if not game else 7,"#fff4c5")
    return image


def intro():
    image = Image.new("RGB", (240,160), "#d52807")
    d = ImageDraw.Draw(image)
    lettering(d,120,38,"T H E",10,"black")
    lettering(d,72,78,"EARTHB",28,"black")
    lettering(d,202,78,"UND",28,"black")
    globe = Image.open("build/globe.png").resize((34,34))
    mask = Image.new("L",globe.size)
    ImageDraw.Draw(mask).ellipse((0,0,33,33),255)
    image.paste(globe,(134,61),mask)
    lettering(d,120,111,"C O L L E C T I O N",14,"#ffdd68",1)
    return image


def selector(selected, phase=0, loading=False):
    """Move the two shells apart, exchange depth and settle into opposite slots."""
    image = Image.open("build/checker.png").convert("RGB")
    d = ImageDraw.Draw(image)
    d.rectangle((46,8,193,23), "black")
    lettering(d,120,15,"Loading..." if loading else "Which game will you play?",9,"white")
    for front in (False, True):
        game = selected if front else 1-selected
        cart = shell(game)
        if not front:
            cart = Image.blend(cart, Image.new("RGBA",cart.size,"#100e23"),0.51)
            cart.putalpha(shell(game).getchannel("A"))
        x = (65 if front else 43) + (1 if front else -1)*phase
        y = (71 if front else 26) + (1 if front else -1)*phase*2
        image.paste(cart,(x,y),cart)
    return image
