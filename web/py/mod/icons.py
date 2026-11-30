"""Original 16x16 tool icons for the inventory menu (the game shows all tools as the same bag).

Pixel key: . transparent, k outline, w wood, l light wood, m metal, h metal highlight,
           n net mesh, s fishing line, r bobber red, x bobber white
"""
import struct

ICONS = {
    "rod": [
        "...............k",
        "..............kh",
        ".............kms",
        "............kw.s",
        "...........kw..s",
        "..........kw...s",
        ".........kw....s",
        "........kw.....s",
        ".......kw......s",
        "......kw.....kks",
        ".....kw.....krrk",
        "....kwk.....kxxk",
        "...kwlk......kk.",
        "..kwlk..........",
        ".kwlk...........",
        ".kkk............",
    ],
    "axe": [
        "........kkkk....",
        ".......khhhmk...",
        "......khhmmmmk..",
        ".....kkhmmmmmmk.",
        "....kwkkmmmmmmk.",
        "...kwlk.kkmmmk..",
        "..kwlk....kkk...",
        "..kwk...........",
        ".kwlk...........",
        ".kwk............",
        "kwlk............",
        "kwk.............",
        "kwk.............",
        "kk..............",
        "................",
        "................",
    ],
    "net": [
        ".......kkkkk....",
        ".....kkmmmmmkk..",
        "....kmnmnmnmnmk.",
        "...kmnmnmnmnmnk.",
        "...kmmnmnmnmnmk.",
        "...kmnmnmnmnmk..",
        "...kkmmnmnmmkk..",
        "....kkkmkkkk....",
        "....kwk.........",
        "...kwlk.........",
        "..kwlk..........",
        "..kwk...........",
        ".kwlk...........",
        ".kwk............",
        "kwk.............",
        "kk..............",
    ],
    "shovel": [
        "..........kk....",
        ".........kwlk...",
        "........kwlk....",
        ".......kwlk.....",
        "......kwlk......",
        ".....kwlk.......",
        "....kwlk........",
        "...kkwk.........",
        "..khhmkk........",
        ".khhmmmmk.......",
        "khmmmmmmk.......",
        "khmmmmmk........",
        "kmmmmmk.........",
        ".kmmmk..........",
        "..kkk...........",
        "................",
    ],
}
ORDER = ["rod", "axe", "net", "shovel"]
INDEX = {c: i for i, c in enumerate(".kwlmhnsrxgd")}   # g = green, d = dark green


def rgb15(r, g, b):
    return (r >> 3) | ((g >> 3) << 5) | ((b >> 3) << 10)


def palette(golden):
    metal = [(214, 168, 40), (255, 232, 120)] if golden else [(120, 128, 144), (208, 216, 224)]
    cols = [(0, 0, 0), (40, 32, 32), (150, 96, 48), (204, 150, 88), metal[0], metal[1],
            (240, 240, 240), (200, 200, 210), (224, 48, 40), (250, 250, 250),
            (72, 200, 72), (24, 96, 24)]
    cols += [(0, 0, 0)] * (16 - len(cols))
    return struct.pack("<16H", *(rgb15(*c) for c in cols))


def tiles_2d():
    """4bpp tile data for the icons laid out for 2D OBJ mapping: icon i's top half is tiles
    (2i, 2i+1) of row 0 and its bottom half the same columns of row 1. Returns (row0, row1)."""
    rows = [bytearray(), bytearray()]
    for name in ORDER:
        art = ICONS[name]
        assert len(art) == 16 and all(len(r) == 16 for r in art), name
        for half in range(2):
            for tx in range(2):
                for y in range(8):
                    line = art[half * 8 + y][tx * 8:tx * 8 + 8]
                    px = [INDEX[c] for c in line]
                    rows[half] += bytes(px[i] | (px[i + 1] << 4) for i in range(0, 8, 2))
    return bytes(rows[0]), bytes(rows[1])


# 8x8 digits for collection counts (k = outline, n = white)
DIGITS = [
    [".kkkkk..", "kknnnkk.", "knnknnk.", "knnknnk.", "knnknnk.", "knnknnk.", "kknnnkk.", ".kkkkk.."],
    ["..kkk...", ".kknk...", "knnnk...", "kknnk...", ".knnk...", ".knnk...", "kknnkk..", "knnnnk.."],
    [".kkkkk..", "kknnnkk.", "kkkknnk.", "..kknnk.", ".kknnkk.", "kknnkk..", "knnnnnk.", "kkkkkkk."],
    ["kkkkkk..", "knnnnkk.", "kkkknnk.", ".knnnkk.", "kkkknnk.", "kkkknnk.", "knnnnkk.", "kkkkkk.."],
    ["...kkk..", "..kknk..", ".kknnk..", "kknknk..", "knnnnnk.", "kkkknkk.", "...knk..", "...kkk.."],
    ["kkkkkkk.", "knnnnnk.", "knnkkkk.", "knnnnkk.", "kkkknnk.", "kkkknnk.", "knnnnkk.", "kkkkkk.."],
    [".kkkkk..", "kknnnkk.", "knnkkkk.", "knnnnkk.", "knnknnk.", "knnknnk.", "kknnnkk.", ".kkkkk.."],
    ["kkkkkkk.", "knnnnnk.", "kkkknnk.", "..knnkk.", ".kknnk..", ".knnkk..", ".knnk...", ".kkkk..."],
    [".kkkkk..", "kknnnkk.", "knnknnk.", "kknnnkk.", "knnknnk.", "knnknnk.", "kknnnkk.", ".kkkkk.."],
    [".kkkkk..", "kknnnkk.", "knnknnk.", "knnknnk.", "kknnnnk.", "kkkknnk.", "kknnnkk.", ".kkkkk.."],
]


def digit_tiles():
    out = bytearray()
    for d in DIGITS:
        assert len(d) == 8 and all(len(r) == 8 for r in d)
        for row in d:
            px = [INDEX[c] for c in row]
            out += bytes(px[i] | (px[i + 1] << 4) for i in range(0, 8, 2))
    return bytes(out)


CHECK = ["......dd", ".....dgd", "....dggd", "dd.dggd.", "dgdggd..", "dggggd..", ".dggd...", "..dd...."]


def check_tile():
    out = bytearray()
    for row in CHECK:
        px = [INDEX[c] for c in row]
        out += bytes(px[i] | (px[i + 1] << 4) for i in range(0, 8, 2))
    return bytes(out)


# 5x7 font (each glyph: 7 rows of 5 bits, MSB = left), drawn white with a dark shadow in an 8x8 cell
FONT5x7 = {
    " ": [0, 0, 0, 0, 0, 0, 0],
    "A": [14, 17, 17, 31, 17, 17, 17], "B": [30, 17, 17, 30, 17, 17, 30], "C": [14, 17, 16, 16, 16, 17, 14],
    "D": [30, 17, 17, 17, 17, 17, 30], "E": [31, 16, 16, 30, 16, 16, 31], "F": [31, 16, 16, 30, 16, 16, 16],
    "G": [14, 17, 16, 23, 17, 17, 15], "H": [17, 17, 17, 31, 17, 17, 17], "I": [14, 4, 4, 4, 4, 4, 14],
    "J": [7, 2, 2, 2, 2, 18, 12], "K": [17, 18, 20, 24, 20, 18, 17], "L": [16, 16, 16, 16, 16, 16, 31],
    "M": [17, 27, 21, 21, 17, 17, 17], "N": [17, 17, 25, 21, 19, 17, 17], "O": [14, 17, 17, 17, 17, 17, 14],
    "P": [30, 17, 17, 30, 16, 16, 16], "Q": [14, 17, 17, 17, 21, 18, 13], "R": [30, 17, 17, 30, 20, 18, 17],
    "S": [15, 16, 16, 14, 1, 1, 30], "T": [31, 4, 4, 4, 4, 4, 4], "U": [17, 17, 17, 17, 17, 17, 14],
    "V": [17, 17, 17, 17, 17, 10, 4], "W": [17, 17, 17, 21, 21, 21, 10], "X": [17, 17, 10, 4, 10, 17, 17],
    "Y": [17, 17, 10, 4, 4, 4, 4], "Z": [31, 1, 2, 4, 8, 16, 31],
    "a": [0, 0, 14, 1, 15, 17, 15], "b": [16, 16, 22, 25, 17, 17, 30], "c": [0, 0, 14, 16, 16, 17, 14],
    "d": [1, 1, 13, 19, 17, 17, 15], "e": [0, 0, 14, 17, 31, 16, 14], "f": [6, 9, 8, 28, 8, 8, 8],
    "g": [0, 15, 17, 17, 15, 1, 14], "h": [16, 16, 22, 25, 17, 17, 17], "i": [4, 0, 12, 4, 4, 4, 14],
    "j": [2, 0, 6, 2, 2, 18, 12], "k": [16, 16, 18, 20, 24, 20, 18], "l": [12, 4, 4, 4, 4, 4, 14],
    "m": [0, 0, 26, 21, 21, 17, 17], "n": [0, 0, 22, 25, 17, 17, 17], "o": [0, 0, 14, 17, 17, 17, 14],
    "p": [0, 0, 30, 17, 30, 16, 16], "q": [0, 0, 13, 19, 15, 1, 1], "r": [0, 0, 22, 25, 16, 16, 16],
    "s": [0, 0, 14, 16, 14, 1, 30], "t": [8, 8, 28, 8, 8, 9, 6], "u": [0, 0, 17, 17, 17, 19, 13],
    "v": [0, 0, 17, 17, 17, 10, 4], "w": [0, 0, 17, 17, 21, 21, 10], "x": [0, 0, 17, 10, 4, 10, 17],
    "y": [0, 0, 17, 17, 15, 1, 14], "z": [0, 0, 31, 2, 4, 8, 31],
    "0": [14, 17, 19, 21, 25, 17, 14], "1": [4, 12, 4, 4, 4, 4, 14], "2": [14, 17, 1, 2, 4, 8, 31],
    "3": [31, 2, 4, 2, 1, 17, 14], "4": [2, 6, 10, 18, 31, 2, 2], "5": [31, 16, 30, 1, 1, 17, 14],
    "6": [6, 8, 16, 30, 17, 17, 14], "7": [31, 1, 2, 4, 8, 8, 8], "8": [14, 17, 17, 14, 17, 17, 14],
    "9": [14, 17, 17, 15, 1, 2, 12], "/": [1, 1, 2, 4, 8, 16, 16], ".": [0, 0, 0, 0, 0, 12, 12], ":": [0, 12, 12, 0, 12, 12, 0],
    ",": [0, 0, 0, 0, 12, 4, 8], "?": [14, 17, 1, 2, 4, 0, 4], "'": [4, 4, 8, 0, 0, 0, 0], "!": [4, 4, 4, 4, 4, 0, 4],
    "<": [2, 4, 8, 16, 8, 4, 2], ">": [8, 4, 2, 1, 2, 4, 8],
}
FONT_CHARS = "".join(sorted(FONT5x7))


def font_tiles():
    """One 8x8 4bpp tile per FONT_CHARS glyph: white (6) with a dark (1) shadow down-right."""
    out = bytearray()
    for ch in FONT_CHARS:
        g = FONT5x7[ch]
        px = [[0] * 8 for _ in range(8)]
        for y in range(7):
            for x in range(5):
                if g[y] >> (4 - x) & 1:
                    if px[y + 1][x + 2] == 0: px[y + 1][x + 2] = 1
        for y in range(7):
            for x in range(5):
                if g[y] >> (4 - x) & 1: px[y][x + 1] = 6
        for row in px:
            out += bytes(row[i] | (row[i + 1] << 4) for i in range(0, 8, 2))
    return bytes(out)
