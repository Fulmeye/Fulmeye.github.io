import array
import json
import math
import random
import sys
from pathlib import Path
import pygame

pygame.mixer.pre_init(22050, -16, 2, 512)
pygame.init()

VERSION = "Everdeep_V91"
HOTBAR_SLOTS = 8
SCREEN_W, SCREEN_H = 960, 640
FPS = 60
# Reusable render surfaces keyed by purpose and dimensions. Keep this cache small:
# gameplay only needs a handful of viewport sizes during normal operation.
_RENDER_SURFACE_CACHE = {}
_CAVE_BACKDROP_READY = set()

def _cached_render_surface(key, size, flags=0):
    cache_key = (key, tuple(size), flags)
    surf = _RENDER_SURFACE_CACHE.get(cache_key)
    if surf is None:
        surf = pygame.Surface(size, flags)
        _RENDER_SURFACE_CACHE[cache_key] = surf
        # Avoid unbounded growth if the user resizes the window repeatedly.
        if len(_RENDER_SURFACE_CACHE) > 12:
            oldest = next(iter(_RENDER_SURFACE_CACHE))
            if oldest != cache_key:
                _RENDER_SURFACE_CACHE.pop(oldest, None)
                if oldest[0] == "cave_backdrop":
                    _CAVE_BACKDROP_READY.discard(oldest[1])
    return surf

TILE = 32
WORLD_W, WORLD_H = 180, 64
# Magnify the complete gameplay camera, not the player model alone.
GAMEPLAY_ZOOM = 1.35


def in_bounds(tx: int, ty: int) -> bool:
    """Return whether a tile coordinate is inside the generated world."""
    return 0 <= tx < WORLD_W and 0 <= ty < WORLD_H
GRAVITY = 1550.0
MOVE_SPEED = 215.0
SPRINT_SPEED = 315.0
JUMP_SPEED = 590.0
REACH = TILE * 5
FALL_DAMAGE_START = TILE * 4
FALL_DAMAGE_PER_TILE = 5.0
MAX_STACK = 64
SAVE_FILE = Path("everdeep_save.json")

# Block IDs
(
    AIR, GRASS, DIRT, STONE, WOOD, LEAVES, TORCH, COAL, CRAFTING_TABLE,
    COBBLESTONE, PLANKS, IRON_ORE, GOLD_ORE, FURNACE, SAPLING, CHEST, FARMLAND, WHEAT_CROP,
    STONE_BRICK, SAND, SANDSTONE, SNOW_BLOCK, SNOW_LAYER, BIRCH_WOOD, BIRCH_LEAVES,
    SPRUCE_WOOD, SPRUCE_LEAVES, DIAMOND_ORE, GLASS, FENCE, DOOR_CLOSED, DOOR_OPEN,
    LANTERN, TALL_GRASS, FLOWER, CACTUS, CARROT_CROP, BIRCH_SAPLING, SPRUCE_SAPLING,
    BIRCH_PLANKS, SPRUCE_PLANKS, BED, TOMBSTONE,
    WOOD_WALL, STONE_WALL, LADDER
) = range(46)
FERN, BUSH, MUSHROOM, BLUE_FLOWER, SHELF_MUSHROOM, BEE_NEST, FALLEN_LOG = range(46, 53)
CAVE_MOSS, GLOW_CRYSTAL, STALACTITE, STALAGMITE = range(53, 57)
WATER = 57
KELP, CORAL, OCEAN_FISH = range(58, 61)
CAVE_FLOOR = 61
SUGAR_CANE = 62
RAIL = 63

PLANK_BLOCKS = {PLANKS, BIRCH_PLANKS, SPRUCE_PLANKS}
WALL_BLOCKS = {WOOD_WALL, STONE_WALL}
UTILITY_BLOCKS = {CHEST, CRAFTING_TABLE, FURNACE}
TREE_LAYER_PLACEABLE = {FENCE, CHEST, CRAFTING_TABLE, FURNACE, WOOD_WALL, STONE_WALL, LADDER, TORCH, LANTERN}
LIGHT_ITEMS = {TORCH, LANTERN}
FOOD_ITEMS = {"raw_beef", "cooked_beef", "raw_pork", "cooked_pork", "raw_chicken", "cooked_chicken", "apple", "wheat", "carrot", "bread", "rotten_flesh"}
FUEL_ITEMS = {
    "coal": 8,
    COAL: 8,
    WOOD: 3, BIRCH_WOOD: 3, SPRUCE_WOOD: 3,
    PLANKS: 2, BIRCH_PLANKS: 2, SPRUCE_PLANKS: 2,
    "stick": 1,
}
SMELT_RECIPES = {
    "raw_beef": ("cooked_beef", 1),
    "raw_pork": ("cooked_pork", 1),
    "raw_chicken": ("cooked_chicken", 1),
    "raw_iron": ("iron_ingot", 1),
    "raw_gold": ("gold_ingot", 1),
    IRON_ORE: ("iron_ingot", 1),
    GOLD_ORE: ("gold_ingot", 1),
    COBBLESTONE: (STONE, 1),
    SAND: (GLASS, 1),
}

TOOL_MAX_DURABILITY = {
    "wooden_hoe": 59,
    "wooden_shovel": 59,
    "wooden_pickaxe": 59,
    "wooden_axe": 59,
    "wooden_sword": 59,
    "stone_pickaxe": 131,
    "stone_axe": 131,
    "stone_shovel": 131,
    "stone_sword": 131,
    "iron_pickaxe": 250,
    "iron_axe": 250,
    "iron_shovel": 250,
    "iron_sword": 250,
    "golden_pickaxe": 64,
    "golden_axe": 64,
    "golden_shovel": 64,
    "golden_sword": 64,
    "diamond_pickaxe": 1561,
    "diamond_axe": 1561,
    "diamond_shovel": 1561,
    "diamond_sword": 1561,
    "bow": 384,
    "leather_cap": 55,
    "leather_tunic": 80,
    "leather_leggings": 75,
    "leather_boots": 65,
    "gold_helmet": 77,
    "gold_chestplate": 112,
    "gold_leggings": 105,
    "gold_boots": 91,
    "iron_helmet": 165,
    "iron_chestplate": 240,
    "iron_leggings": 225,
    "iron_boots": 195,
    "diamond_helmet": 363,
    "diamond_chestplate": 528,
    "diamond_leggings": 495,
    "diamond_boots": 429,
}

ARMOR_DEFENSE = {
    "leather_cap": 0.04, "leather_tunic": 0.07, "leather_leggings": 0.05, "leather_boots": 0.04,
    "gold_helmet": 0.07, "gold_chestplate": 0.11, "gold_leggings": 0.09, "gold_boots": 0.06,
    "iron_helmet": 0.09, "iron_chestplate": 0.15, "iron_leggings": 0.12, "iron_boots": 0.09,
    "diamond_helmet": 0.13, "diamond_chestplate": 0.21, "diamond_leggings": 0.17, "diamond_boots": 0.13,
}

def armor_slot_for_item(item) -> str | None:
    if not isinstance(item, str):
        return None
    if item.endswith("_cap") or item.endswith("_helmet"):
        return "head"
    if item.endswith("_tunic") or item.endswith("_chestplate"):
        return "chest"
    if item.endswith("_leggings"):
        return "legs"
    if item.endswith("_boots"):
        return "feet"
    return None

CUTE_NAMES = {
    "cow": ["Bessie", "Barnaby", "Mochi", "Maple", "Clover", "Buttercup", "Oreo", "Hazel"],
    "sheep": ["Woolly", "Pip", "Bramble", "Cloud", "Daisy", "Fluffy", "Pebble", "Cotton"],
    "pig": ["Poppy", "Truffle", "Bacon", "Pudding", "Porkchop", "Mallow"],
}

pygame.display.set_caption(f"EVERDEEP ({VERSION})")
screen = pygame.display.set_mode((SCREEN_W, SCREEN_H))
clock = pygame.time.Clock()

_BACKDROP_PARALLAX_PAD = 36

def _load_biome_backdrop(filename):
    """Find a biome painting by filename stem in root/assets/backgrounds and cover-crop cleanly."""
    asset_dir = Path(__file__).resolve().parent
    cwd_dir = Path.cwd()
    stem = Path(filename).stem.lower()
    seen_dirs = set()
    folders = []
    for base in (asset_dir, cwd_dir):
        for sub in (base, base / "assets", base / "backgrounds", base / "assets" / "backgrounds"):
            key = str(sub.resolve()) if sub.exists() else str(sub)
            if key not in seen_dirs and sub.is_dir():
                seen_dirs.add(key)
                folders.append(sub)
    valid_exts = {".png", ".jpg", ".jpeg", ".webp"}
    candidates = []
    for folder in folders:
        for entry in sorted(folder.iterdir()):
            if entry.is_file() and entry.stem.lower() == stem and entry.suffix.lower() in valid_exts:
                candidates.append(entry)
    target_w = SCREEN_W
    target_h = SCREEN_H + _BACKDROP_PARALLAX_PAD
    for asset_path in candidates:
        try:
            image = pygame.image.load(str(asset_path)).convert()
            iw, ih = image.get_width(), image.get_height()
            if iw <= 0 or ih <= 0:
                continue
            scale = max(target_w / iw, target_h / ih)
            size = (max(target_w, int(round(iw * scale))), max(target_h, int(round(ih * scale))))
            image = pygame.transform.smoothscale(image, size)
            ox = max(0, (image.get_width() - target_w) // 2)
            oy = max(0, (image.get_height() - target_h) // 2)
            return image.subsurface((ox, oy, target_w, target_h)).copy()
        except (pygame.error, OSError, ValueError):
            continue
    return None


BIOME_BACKDROPS = {
    "forest": _load_biome_backdrop("Forest_background_10.webp"),
    "desert": _load_biome_backdrop("Desert_background_1.webp"),
    "snow": _load_biome_backdrop("Snow_biome_background_6.webp"),
}
_BACKDROP_BLEND_SURF = pygame.Surface((SCREEN_W, SCREEN_H)).convert()
_BACKDROP_TINT_SURF = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
_PARALLAX_SCENERY_CACHE: dict[tuple[str, bool], pygame.Surface] = {}


def _get_parallax_scenery(biome_name: str, is_day: bool):
    """Pre-render static biome silhouettes once; per-frame work is just a blit."""
    key = (biome_name, bool(is_day))
    cached = _PARALLAX_SCENERY_CACHE.get(key)
    if cached is not None:
        return cached
    width, height = SCREEN_W * 2, SCREEN_H
    layer = pygame.Surface((width, height), pygame.SRCALPHA).convert_alpha()
    if biome_name == "forest":
        ridge = (65, 111, 79) if is_day else (27, 53, 48)
        ridge2 = (48, 91, 66) if is_day else (20, 42, 39)
        for i in range(-2, width // 100 + 3):
            bx = i * 100
            base = 190 + int(18 * math.sin(i * 1.7))
            pygame.draw.polygon(layer, ridge, [(bx-36, base), (bx+12, base-82), (bx+65, base)])
            pygame.draw.polygon(layer, ridge2, [(bx+20, base+8), (bx+74, base-58), (bx+126, base+8)])
            for txp, topy, tw in ((bx+5, base-36, 22), (bx+65, base-27, 18)):
                pygame.draw.rect(layer, (72, 57, 43), (txp+tw//2-2, topy+20, 4, 34))
                for tier in range(3):
                    yy = topy + tier*13; half = tw//2-tier*2
                    pygame.draw.polygon(layer, ridge2, [(txp+tw//2, yy-12), (txp+tw//2-half, yy+12), (txp+tw//2+half, yy+12)])
    elif biome_name == "desert":
        mesa = (183, 127, 76) if is_day else (74, 54, 52)
        hi = (213, 158, 93) if is_day else (91, 64, 59)
        for i in range(-2, width // 170 + 3):
            bx = i*170; base = 220 + int(12*math.sin(i*1.2))
            pygame.draw.rect(layer, mesa, (bx, base-58, 104, 74))
            pygame.draw.rect(layer, hi, (bx-8, base-64, 120, 12))
            pygame.draw.polygon(layer, mesa, [(bx+105,base-58),(bx+140,base-34),(bx+140,base+12),(bx+105,base+12)])
            cx=bx+145; cactus=(72,112,62) if is_day else (40,69,52)
            pygame.draw.rect(layer,cactus,(cx,base-24,7,36)); pygame.draw.rect(layer,cactus,(cx-6,base-17,6,5)); pygame.draw.rect(layer,cactus,(cx-6,base-22,5,9))
    elif biome_name == "snow":
        mountain = (133, 163, 194) if is_day else (43, 58, 82)
        cap = (225, 237, 247) if is_day else (106, 125, 150)
        for i in range(-2, width // 150 + 3):
            bx=i*150; peak=84+int(16*math.sin(i*1.4)); base=224
            pygame.draw.polygon(layer,mountain,[(bx-25,base),(bx+55,peak),(bx+132,base)])
            pygame.draw.polygon(layer,cap,[(bx+55,peak),(bx+32,peak+42),(bx+54,peak+31),(bx+70,peak+48)])
            pygame.draw.polygon(layer,(193,215,232) if is_day else (80,101,132),[(bx+55,peak),(bx+132,base),(bx+85,base-4)])
    else:
        far = (116, 159, 112) if is_day else (33, 61, 48)
        near = (82, 132, 91) if is_day else (25, 49, 41)
        for i in range(-2, width // 130 + 3):
            bx=i*130; base=220+int(10*math.sin(i*1.3))
            pygame.draw.polygon(layer,far,[(bx-20,base),(bx+42,base-66),(bx+104,base)])
            pygame.draw.polygon(layer,near,[(bx+40,base+8),(bx+100,base-45),(bx+160,base+8)])
    # A second, low-contrast ridge and sparse flora details soften the horizon.
    ridge_col = (91,133,126) if is_day else (34,58,67)
    mid_col = (48,91,66) if is_day else (22,49,47)
    for i in range(-2, width // 240 + 4):
        fx=i*240; ry=248+int(13*math.sin(i*1.31))
        pygame.draw.polygon(layer,ridge_col,[(fx-20,ry+18),(fx+48,ry-20),(fx+104,ry-5),(fx+164,ry+22),(fx+236,ry+10),(fx+260,height),(fx-20,height)])
        mx=i*180
        if biome_name in ("plains","forest","snow"):
            pygame.draw.rect(layer,mid_col,(mx+38,214,7,25))
            pygame.draw.polygon(layer,mid_col,[(mx+41,174),(mx+23,219),(mx+59,219)])
            pygame.draw.polygon(layer,mid_col,[(mx+41,188),(mx+18,231),(mx+64,231)])
        elif biome_name == "desert":
            dune=(197,151,91) if is_day else (77,60,54)
            pygame.draw.rect(layer,dune,(mx+86,237,56,4)); pygame.draw.rect(layer,dune,(mx+96,231,34,6))
    if biome_name == "forest":
        hi=(91,143,91) if is_day else (39,67,58)
        bark=(112,83,57) if is_day else (50,49,45)
        for i in range(-1,width//100+3):
            bx=i*100; base=190+int(18*math.sin(i*1.7))
            for ox,oy in ((8,-48),(15,-57),(25,-43),(72,-34)):
                pygame.draw.rect(layer,hi,(bx+ox,base+oy,7,4))
            pygame.draw.rect(layer,bark,(bx+10,base-4,3,9))
    elif biome_name == "desert":
        for i in range(-1,width//170+3):
            bx=i*170; base=220+int(12*math.sin(i*1.2))
            pygame.draw.rect(layer,(155,103,65) if is_day else (63,49,49),(bx+12,base-39,76,3))
            pygame.draw.rect(layer,(231,181,113) if is_day else (105,75,65),(bx+24,base-24,62,2))
    elif biome_name == "snow":
        for i in range(-1,width//150+3):
            bx=i*150; peak=84+int(16*math.sin(i*1.4))
            pygame.draw.rect(layer,(112,145,180) if is_day else (49,68,99),(bx+54,peak+34,4,20))
            pygame.draw.rect(layer,(245,250,255) if is_day else (130,151,181),(bx+45,peak+13,18,3))
    else:
        for i in range(-1,width//130+3):
            bx=i*130; base=220+int(10*math.sin(i*1.3))
            stone=(128,137,119) if is_day else (55,73,62)
            grass=(116,160,86) if is_day else (44,78,55)
            pygame.draw.rect(layer,stone,(bx+30,base-8,12,5)); pygame.draw.rect(layer,grass,(bx+92,base-12,3,8))
    _PARALLAX_SCENERY_CACHE[key] = layer
    return layer

def _make_fallback_backdrop(biome):
    """Create a polished, layered pixel-art backdrop when no external art is present."""
    surf = pygame.Surface((SCREEN_W, SCREEN_H + _BACKDROP_PARALLAX_PAD)).convert()
    palettes = {
        "plains": ((103, 166, 218), (211, 230, 238), (117, 160, 128), (67, 112, 84)),
        "forest": ((77, 137, 171), (188, 215, 199), (76, 130, 91), (37, 82, 62)),
        "desert": ((202, 143, 91), (246, 211, 158), (183, 132, 83), (116, 79, 57)),
        "snow": ((113, 158, 203), (218, 233, 244), (153, 183, 208), (88, 119, 151)),
    }
    top, bottom, far_col, near_col = palettes[biome]
    h = surf.get_height()
    for yy in range(h):
        t = yy / max(1, h - 1)
        col = tuple(int(top[i] * (1-t) + bottom[i] * t) for i in range(3))
        pygame.draw.line(surf, col, (0, yy), (SCREEN_W, yy))
    # Soft sun glow and tiny atmospheric cloud banks.
    sun_col = (255, 236, 180) if biome != "snow" else (249, 249, 239)
    pygame.draw.circle(surf, sun_col, (770, 128), 31)
    pygame.draw.circle(surf, (255, 247, 220), (770, 128), 22)
    for cx, cy, cw in ((75, 112, 92), (355, 76, 116), (585, 150, 84), (905, 92, 102)):
        cloud = (235, 244, 246) if biome == "snow" else (245, 247, 241)
        pygame.draw.rect(surf, cloud, (cx, cy, cw, 9))
        pygame.draw.rect(surf, cloud, (cx + 13, cy - 6, cw - 28, 8))
        pygame.draw.rect(surf, (183, 203, 211), (cx + 9, cy + 8, cw - 18, 3))
    # Far ridges, with a pale highlight edge to add depth.
    for i in range(-1, 9):
        x = i * 142 - 28
        peak = 328 + int(20 * math.sin(i * 1.37))
        if biome == "snow":
            pygame.draw.polygon(surf, far_col, [(x, 485), (x+72, peak-38), (x+152, 485)])
            pygame.draw.polygon(surf, (226, 239, 248), [(x+72, peak-38), (x+50, peak+2), (x+72, peak-8), (x+91, peak+8)])
        elif biome == "desert":
            pygame.draw.polygon(surf, far_col, [(x, 486), (x+55, peak+12), (x+92, peak-24), (x+151, 486)])
            pygame.draw.line(surf, (225, 176, 117), (x+52, peak+12), (x+92, peak-24), 3)
        else:
            pygame.draw.polygon(surf, far_col, [(x, 486), (x+68, peak-22), (x+151, 486)])
            pygame.draw.polygon(surf, (149, 183, 143), [(x+68, peak-22), (x+83, peak+2), (x+51, peak+2)])
    # Near silhouettes are biome-specific and deliberately pixel-stepped.
    for i in range(-1, 9):
        x = i * 138 - 20
        base = 456 + int(13 * math.sin(i * 1.2))
        if biome == "forest":
            pygame.draw.rect(surf, (79, 65, 48), (x+43, base-80, 11, 92))
            for tier in range(4):
                yy = base - 98 + tier * 24
                half = 43 - tier * 7
                pygame.draw.polygon(surf, near_col, [(x+48, yy), (x+48-half, yy+43), (x+48+half, yy+43)])
                pygame.draw.line(surf, (75, 125, 78), (x+48, yy+13), (x+48-half+8, yy+37), 3)
        elif biome == "desert":
            pygame.draw.rect(surf, near_col, (x+10, base-45, 102, 54))
            pygame.draw.rect(surf, (210, 157, 96), (x+4, base-49, 113, 8))
            pygame.draw.rect(surf, (77, 117, 68), (x+124, base-36, 7, 43))
            pygame.draw.rect(surf, (77, 117, 68), (x+117, base-25, 7, 6))
        elif biome == "snow":
            pygame.draw.polygon(surf, near_col, [(x, base), (x+62, base-112), (x+138, base)])
            pygame.draw.polygon(surf, (239, 247, 251), [(x+62, base-112), (x+42, base-70), (x+61, base-81), (x+79, base-63)])
            pygame.draw.polygon(surf, (194, 216, 231), [(x+62, base-112), (x+138, base), (x+92, base-5)])
        else:
            pygame.draw.polygon(surf, near_col, [(x, base), (x+67, base-63), (x+138, base)])
            pygame.draw.rect(surf, (120, 157, 91), (x+20, base-7, 20, 7))
            pygame.draw.rect(surf, (140, 175, 104), (x+23, base-10, 11, 3))
    # Layered pixel-cloud highlights and distant atmospheric flecks.
    cloud_hi = (250, 250, 244) if biome != "desert" else (255, 229, 190)
    for cx, cy, width in ((118, 174, 76), (392, 124, 104), (700, 190, 68)):
        pygame.draw.rect(surf, cloud_hi, (cx, cy, width, 7))
        pygame.draw.rect(surf, cloud_hi, (cx+14, cy-6, width-28, 7))
        pygame.draw.line(surf, (201, 218, 220), (cx+7, cy+8), (cx+width-8, cy+8), 2)
    # Small biome-specific accents on the distant ridge.
    if biome == "snow":
        for x in range(30, SCREEN_W, 127):
            pygame.draw.line(surf, (232, 243, 249), (x, 386), (x+13, 378), 2)
    elif biome == "desert":
        for x in range(44, SCREEN_W, 166):
            pygame.draw.rect(surf, (224, 177, 118), (x, 405, 17, 3))
    elif biome == "forest":
        for x in range(55, SCREEN_W, 145):
            pygame.draw.rect(surf, (113, 155, 101), (x, 421, 4, 9))
            pygame.draw.rect(surf, (91, 137, 85), (x-3, 425, 10, 4))

    # Ground-hugging flora silhouettes add a little life without competing with gameplay.
    if biome in ("plains", "forest"):
        for x in range(25, SCREEN_W, 83):
            pygame.draw.rect(surf, near_col, (x, 468, 2, 12))
            pygame.draw.rect(surf, (178, 196, 127), (x-3, 464, 3, 4))
            pygame.draw.rect(surf, (242, 195, 172), (x+2, 461, 4, 4))
    return surf

for _biome_name in ("plains", "forest", "desert", "snow"):
    if BIOME_BACKDROPS.get(_biome_name) is None:
        BIOME_BACKDROPS[_biome_name] = _make_fallback_backdrop(_biome_name)

class _MinecraftPixelFont:
    """Compact, square-edged pixel font renderer with a Minecraft-style fallback."""
    def __init__(self, size, bold=False):
        self.size = size
        self.bold = bold
        # Prefer an installed Minecraft/Minecraftia-style face; fall back to a
        # monospaced face and enlarge it with nearest-neighbour scaling.
        font_path = None
        # A local Monocraft.ttf (OFL-licensed Minecraft-UI-inspired font) takes
        # priority, so the game can use the same typeface on every computer.
        try:
            local_font = Path(__file__).with_name("Monocraft.ttf")
            if local_font.exists():
                font_path = str(local_font)
        except Exception:
            font_path = None
        for candidate in ("Monocraft", "Minecraft", "Minecraftia", "Press Start 2P", "DejaVu Sans Mono"):
            if font_path:
                break
            try:
                font_path = pygame.font.match_font(candidate)
            except Exception:
                font_path = None
        base_size = max(7, int(round(size * 0.82)))
        # pygame's built-in default font is always available and avoids a noisy
        # system-font lookup on minimal Linux/headless installations.
        self.base = pygame.font.Font(font_path, base_size) if font_path else pygame.font.Font(None, base_size)

    def render(self, text, antialias, color, background=None):
        raw = self.base.render(str(text), False, color, background)
        target = (max(1, int(round(raw.get_width() * self.size / max(1, raw.get_height()) * 0.82))),
                  self.size)
        # Keep text readable while preserving crisp, blocky edges.
        if raw.get_height() != target[1]:
            raw = pygame.transform.scale(raw, target)
        return raw


# Keep ordinary UI copy clean and legible. The Minecraft-inspired face is
# reserved for oversized display headings (title, INVENTORY, GAME PAUSED).
FONT = pygame.font.Font(None, 16)
SMALL = pygame.font.Font(None, 12)
BIG = _MinecraftPixelFont(34, bold=True)

OUTLINE_COL = (20, 22, 24)

PAL = {
    "outline": OUTLINE_COL,
    "grass_top_hi": (146, 206, 98),
    "grass_top": (104, 168, 74),
    "grass_edge": (74, 132, 56),
    "grass_shadow": (48, 92, 42),
    "leaf_rim": (118, 168, 98),
    "leaf_mid": (74, 122, 76),
    "leaf_dark": (48, 86, 58),
    "leaf_deep": (30, 56, 40),
    "birch_leaf_rim": (214, 224, 112),
    "birch_leaf_mid": (144, 188, 76),
    "birch_leaf_dark": (96, 138, 52),
    "spruce_leaf_rim": (96, 146, 92),
    "spruce_leaf_mid": (58, 102, 68),
    "spruce_leaf_dark": (38, 72, 50),
    "dirt_base": (148, 94, 68),
    "dirt_dark": (116, 68, 48),
    "dirt_deep": (86, 48, 34),
    "dirt_speck_hi": (184, 126, 94),
    "dirt_speck_mid": (164, 108, 78),
    "birch_white": (236, 228, 224),
    "birch_shade": (202, 188, 186),
    "birch_mark": (88, 68, 74),
    "oak_hi": (176, 138, 78),
    "oak_mid": (146, 110, 58),
    "oak_dark": (108, 78, 40),
    "spruce_hi": (136, 92, 56),
    "spruce_mid": (102, 66, 38),
    "spruce_dark": (72, 44, 24),
    "plank_hi": (214, 178, 114),
    "plank_mid": (186, 148, 88),
    "plank_dark": (142, 108, 58),
    "birch_plank_hi": (244, 230, 176),
    "birch_plank_mid": (220, 202, 144),
    "birch_plank_dark": (174, 154, 102),
    "spruce_plank_hi": (154, 112, 66),
    "spruce_plank_mid": (122, 86, 48),
    "spruce_plank_dark": (86, 58, 30),
    "stone_hi": (136, 134, 142),
    "stone_mid": (104, 102, 110),
    "stone_dark": (74, 72, 80),
    "stone_seam": (48, 46, 54),
    "sand_hi": (244, 230, 174),
    "sand_mid": (220, 204, 146),
    "sand_dark": (186, 168, 114),
    "snow_hi": (252, 254, 255),
    "snow_mid": (234, 242, 250),
    "snow_dark": (198, 212, 228),
    "coal": (28, 26, 32),
    "iron": (218, 186, 164),
    "gold": (252, 214, 68),
    "diamond": (86, 238, 228),
    "flower_red": (218, 44, 44),
    "flower_yellow": (252, 214, 56),
}

# ---------------------------------------------------------------------------
# Procedural Foley & Ambient Music Engine
# ---------------------------------------------------------------------------

_SOUNDS: dict[str, pygame.mixer.Sound] = {}
_MUSIC_DAY: pygame.mixer.Sound | None = None
_MUSIC_NIGHT: pygame.mixer.Sound | None = None
_MUSIC_CHANNEL: pygame.mixer.Channel | None = None
_MUSIC_MODE: str = ""
_FOOTSTEP_TIMER = 0.0

settings = {
    "auto_save": True,
    "auto_save_interval": 45.0,
    "sound_enabled": True,
    "music_enabled": True,
    "music_volume": 0.42,
    "show_recipes": True,
    "show_minimap": True,
    "day_cycle": True,
    "weather_enabled": True,
    "hardcore": False,
}
auto_save_timer = 0.0
pause_menu_open = False
start_menu_settings_open = False

held_popup_text = ""
held_popup_timer = 0.0
HELD_POPUP_DURATION = 1.6

WOOD_BLOCKS = {WOOD, BIRCH_WOOD, SPRUCE_WOOD}
LEAVES_BLOCKS = {LEAVES, BIRCH_LEAVES, SPRUCE_LEAVES}
SAPLING_BLOCKS = {SAPLING, BIRCH_SAPLING, SPRUCE_SAPLING}
PLANT_BLOCKS = {
    SAPLING, BIRCH_SAPLING, SPRUCE_SAPLING,
    WHEAT_CROP, CARROT_CROP, TALL_GRASS, FLOWER, SNOW_LAYER, CACTUS,
    FERN, BUSH, MUSHROOM, BLUE_FLOWER, SHELF_MUSHROOM, BEE_NEST, FALLEN_LOG,
    KELP, CORAL, OCEAN_FISH, SUGAR_CANE,
}
CUTOUT_BLOCKS = {
    WATER, CAVE_MOSS, GLOW_CRYSTAL, STALACTITE, STALAGMITE,
    SAPLING, BIRCH_SAPLING, SPRUCE_SAPLING,
    WHEAT_CROP, CARROT_CROP, TALL_GRASS, FLOWER, FERN, BUSH, MUSHROOM, BLUE_FLOWER, SHELF_MUSHROOM, BEE_NEST, FALLEN_LOG,
    SNOW_LAYER, FENCE, DOOR_CLOSED, DOOR_OPEN, TORCH, LANTERN, CACTUS, LADDER,
    KELP, CORAL, OCEAN_FISH, SUGAR_CANE, RAIL,
}
NON_SOLID_SCENERY = {
    AIR, WATER, TORCH, SAPLING, BIRCH_SAPLING, SPRUCE_SAPLING,
    WHEAT_CROP, SNOW_LAYER, DOOR_OPEN, LANTERN, TALL_GRASS, FLOWER, CARROT_CROP,
    WOOD_WALL, STONE_WALL, LADDER, FERN, BUSH, MUSHROOM, BLUE_FLOWER, SHELF_MUSHROOM, BEE_NEST, FALLEN_LOG,
    CAVE_MOSS, GLOW_CRYSTAL, STALACTITE, STALAGMITE, KELP, CORAL, OCEAN_FISH, SUGAR_CANE, RAIL,
}

player_placed_cacti: set[tuple[int, int]] = set()

# Open exploration state: once discovered, areas remain visible on the map and world
explored_tiles: list[list[bool]] = [[False for _ in range(WORLD_W)] for _ in range(WORLD_H)]
# A separate foreground canopy lets leaves visually cover trunk tiles while
# retaining the log underneath until the leaf tile itself is mined.
tree_canopy_layer: list[list[int]] = [[AIR for _ in range(WORLD_W)] for _ in range(WORLD_H)]
background_layer: list[list[int]] = [[AIR for _ in range(WORLD_W)] for _ in range(WORLD_H)]
_BACKGROUND_TEXTURES: dict[int, pygame.Surface] = {}
_minimap_surf: pygame.Surface | None = None
_minimap_dirty: bool = True
_minimap_refresh_timer: float = 0.0
full_map_open: bool = False
full_map_pan_x: float = 0.0
full_map_pan_y: float = 0.0
full_map_zoom: float = 4.0
_last_vis_center: tuple[int, int] | None = None
_light_glow_cache: dict[tuple[int, int, int, int], pygame.Surface] = {}
_light_mask_cache: dict[tuple[int, int], pygame.Surface] = {}


def _make_sound(samples: list[float], sample_rate: int = 22050) -> pygame.mixer.Sound:
    buf = array.array("h")
    for s in samples:
        clamped = max(-1.0, min(1.0, s))
        buf.append(int(clamped * 32767))
    return pygame.mixer.Sound(buffer=buf.tobytes())


def _lowpass(samples: list[float], alpha: float) -> list[float]:
    out = []
    y = 0.0
    for x in samples:
        y += alpha * (x - y)
        out.append(y)
    return out


def _bandpass(samples: list[float], lp_alpha: float, hp_alpha: float) -> list[float]:
    lp = _lowpass(samples, lp_alpha)
    out = []
    hp = 0.0
    prev_x = 0.0
    for x in lp:
        hp = hp_alpha * (hp + x - prev_x)
        prev_x = x
        out.append(hp)
    return out


def _block_material(block: int) -> str:
    if block in (GRASS, DIRT, FARMLAND, SAND, SNOW_BLOCK, SNOW_LAYER, TALL_GRASS, FLOWER, CARROT_CROP):
        return "earth"
    if block in (STONE, COBBLESTONE, STONE_BRICK, SANDSTONE, COAL, IRON_ORE, GOLD_ORE, DIAMOND_ORE, FURNACE, GLASS, TOMBSTONE, STONE_WALL):
        return "stone"
    if block in WOOD_BLOCKS or block in PLANK_BLOCKS or block in (CRAFTING_TABLE, CHEST, FENCE, DOOR_CLOSED, DOOR_OPEN, BED, WOOD_WALL, LADDER):
        return "wood"
    if block in LEAVES_BLOCKS or block in SAPLING_BLOCKS or block in (WHEAT_CROP, CACTUS):
        return "leaves"
    if block in (TORCH, LANTERN):
        return "torch"
    return "earth"


def _build_ambient_loop(sr: int, duration_s: float, notes: list[float], base_amp: float, dark: bool) -> pygame.mixer.Sound:
    total = int(sr * duration_s)
    samples = [0.0] * total
    note_len = total // max(1, len(notes))
    for idx, freq in enumerate(notes):
        start = idx * note_len
        end = min(total, start + note_len)
        for i in range(start, end):
            local_t = (i - start) / max(1, end - start)
            env = math.sin(min(1.0, local_t * 4.0) * math.pi / 2.0) * ((1.0 - local_t) ** 0.75)
            phase = 2.0 * math.pi * freq * (i / sr)
            tone = math.sin(phase) * 0.65 + math.sin(phase * 0.5) * 0.25 + math.sin(phase * 2.0) * 0.10
            pad = math.sin(2.0 * math.pi * (freq * (0.75 if dark else 1.5)) * (i / sr)) * 0.14
            samples[i] += (tone + pad) * base_amp * env
    return _make_sound(_lowpass(samples, 0.08 if dark else 0.14), sr)


def _init_sounds() -> None:
    global _MUSIC_DAY, _MUSIC_NIGHT, _MUSIC_CHANNEL
    if _SOUNDS:
        return
    sr = 22050
    rng_s = random.Random(4242)

    def white(n: int) -> list[float]:
        return [rng_s.random() * 2.0 - 1.0 for _ in range(n)]

    for mat, lp_a, hp_a, pitch, amp in [
        ("earth",  0.14, 0.72, 92.0, 0.20),
        ("stone",  0.36, 0.85, 175.0, 0.22),
        ("wood",   0.22, 0.78, 132.0, 0.21),
        ("leaves", 0.45, 0.90, 210.0, 0.15),
    ]:
        for v_idx, p_mult in enumerate((0.95, 1.06)):
            n = int(0.075 * sr)
            n_buf = _bandpass(white(n), lp_a, hp_a)
            samples = []
            for i in range(n):
                t = i / n
                env = math.sin(min(1.0, t * 5.0) * math.pi / 2.0) * ((1.0 - t) ** 2.1)
                thump = math.sin(2.0 * math.pi * (pitch * p_mult * (1.0 - 0.35 * t)) * (i / sr)) * 0.45
                samples.append((n_buf[i] * 0.75 + thump) * amp * env)
            _SOUNDS[f"step_{mat}_{v_idx}"] = _make_sound(samples, sr)

    na = int(0.14 * sr)
    a_band = _bandpass(white(na), 0.34, 0.76)
    anim_s = []
    for i in range(na):
        t = i / na
        env = math.sin(min(1.0, t * 6.0) * math.pi / 2.0) * ((1.0 - t) ** 1.8)
        bleat = math.sin(2.0 * math.pi * (240.0 + 70.0 * math.sin(t * math.pi)) * (i / sr)) * 0.35
        anim_s.append((a_band[i] * 0.7 + bleat) * 0.22 * env)
    _SOUNDS["animal_hit"] = _make_sound(anim_s, sr)

    nd = int(0.16 * sr)
    d_band = _bandpass(white(nd), 0.28, 0.74)
    drop_s = []
    for i in range(nd):
        t = i / nd
        env = ((1.0 - t) ** 1.6) * (0.75 + 0.25 * math.sin(2.0 * math.pi * 24.0 * (i / sr)))
        drop_s.append(d_band[i] * 0.25 * env)
    _SOUNDS["item_drop"] = _make_sound(drop_s, sr)

    n_jump = int(0.095 * sr)
    j_noise = _bandpass(white(n_jump), 0.18, 0.78)
    jump_s = []
    for i in range(n_jump):
        t = i / n_jump
        env = math.sin(min(1.0, t * 4.0) * math.pi / 2.0) * ((1.0 - t) ** 1.7)
        push = math.sin(2.0 * math.pi * (120.0 + 95.0 * t) * (i / sr)) * 0.35
        jump_s.append((j_noise[i] * 0.65 + push) * 0.20 * env)
    _SOUNDS["jump"] = _make_sound(jump_s, sr)

    for mat, hit_lp, hit_freq, hit_amp, brk_lp, brk_amp in [
        ("earth",  0.15, 105.0, 0.22, 0.18, 0.32),
        ("stone",  0.42, 220.0, 0.25, 0.48, 0.36),
        ("wood",   0.26, 155.0, 0.24, 0.32, 0.35),
        ("leaves", 0.50, 240.0, 0.15, 0.55, 0.24),
        ("torch",  0.35, 190.0, 0.18, 0.42, 0.25),
    ]:
        nh = int(0.06 * sr)
        h_band = _bandpass(white(nh), hit_lp, 0.80)
        hit_s = []
        for i in range(nh):
            t = i / nh
            env = (1.0 - t) ** 2.4
            body = math.sin(2.0 * math.pi * (hit_freq * (1.0 - 0.25 * t)) * (i / sr)) * 0.4
            hit_s.append((h_band[i] * 0.75 + body) * hit_amp * env)
        _SOUNDS[f"hit_{mat}"] = _make_sound(hit_s, sr)

        nb = int(0.18 * sr)
        b_band = _bandpass(white(nb), brk_lp, 0.72)
        brk_s = []
        for i in range(nb):
            t = i / nb
            grain = 0.65 + 0.35 * math.sin(2.0 * math.pi * (28.0 if mat == "wood" else 42.0) * (i / sr))
            env = ((1.0 - t) ** 1.5) * grain
            low_rattle = math.sin(2.0 * math.pi * (hit_freq * 0.65 * (1.0 - 0.4 * t)) * (i / sr)) * 0.3
            brk_s.append((b_band[i] * 0.82 + low_rattle) * brk_amp * env)
        _SOUNDS[f"break_{mat}"] = _make_sound(brk_s, sr)

    np_len = int(0.085 * sr)
    p_band = _bandpass(white(np_len), 0.28, 0.76)
    place_s = []
    for i in range(np_len):
        t = i / np_len
        env = math.sin(min(1.0, t * 5.0) * math.pi / 2.0) * ((1.0 - t) ** 2.0)
        thud = math.sin(2.0 * math.pi * (145.0 - 45.0 * t) * (i / sr)) * 0.45
        place_s.append((p_band[i] * 0.65 + thud) * 0.26 * env)
    _SOUNDS["place"] = _make_sound(place_s, sr)

    nc = int(0.12 * sr)
    c_band = _bandpass(white(nc), 0.32, 0.75)
    craft_s = []
    for i in range(nc):
        t = i / nc
        env = ((1.0 - t) ** 1.8) * (0.7 + 0.3 * math.sin(2.0 * math.pi * 36.0 * (i / sr)))
        click = math.sin(2.0 * math.pi * (310.0 if t < 0.4 else 415.0) * (i / sr)) * 0.3
        craft_s.append((c_band[i] * 0.7 + click) * 0.22 * env)
    _SOUNDS["craft"] = _make_sound(craft_s, sr)

    ne = int(0.34 * sr)
    e_band = _bandpass(white(ne), 0.38, 0.74)
    eat_s = []
    for i in range(ne):
        t = i / ne
        bite_phase = (t * 3.0) % 1.0
        bite_env = (
            math.sin(min(1.0, bite_phase * 4.5) * math.pi / 2.0) * ((1.0 - bite_phase) ** 2.3)
            if bite_phase < 0.72 else 0.0
        )
        eat_s.append(e_band[i] * 0.32 * bite_env)
    _SOUNDS["eat"] = _make_sound(eat_s, sr)

    nhurt = int(0.16 * sr)
    hu_low = _lowpass(white(nhurt), 0.12)
    hurt_s = []
    for i in range(nhurt):
        t = i / nhurt
        env = (1.0 - t) ** 1.7
        sub = math.sin(2.0 * math.pi * (115.0 - 55.0 * t) * (i / sr)) * 0.6
        hurt_s.append((hu_low[i] * 0.5 + sub) * 0.34 * env)
    _SOUNDS["hurt"] = _make_sound(hurt_s, sr)

    n_bow = int(0.14 * sr)
    b_noise = _bandpass(white(n_bow), 0.25, 0.85)
    bow_s = []
    for i in range(n_bow):
        t = i / n_bow
        env = ((1.0 - t) ** 2.0)
        twang = math.sin(2.0 * math.pi * (190.0 + 140.0 * t) * (i / sr)) * 0.4
        bow_s.append((b_noise[i] * 0.6 + twang) * 0.22 * env)
    _SOUNDS["bow"] = _make_sound(bow_s, sr)

    _MUSIC_DAY = _build_ambient_loop(
        sr, 8.0,
        [261.63, 329.63, 392.00, 523.25, 392.00, 349.23, 293.66, 392.00],
        0.055, dark=False,
    )
    _MUSIC_NIGHT = _build_ambient_loop(
        sr, 8.0,
        [196.00, 233.08, 293.66, 220.00, 174.61, 220.00, 261.63, 196.00],
        0.050, dark=True,
    )
    _MUSIC_CHANNEL = pygame.mixer.Channel(7)


def play_sound(name: str) -> None:
    if not settings.get("sound_enabled", True):
        return
    _init_sounds()
    snd = _SOUNDS.get(name)
    if snd is not None:
        snd.play()


_EXTERNAL_MUSIC_MODE: str = ""
_MUSIC_TARGET_MODE: str = ""
_MUSIC_FADE_STATE: str = "idle"  # idle | fading_out | fading_in
_MUSIC_CURRENT_VOL: float = 0.0
_EXTERNAL_MUSIC_FILES = {
    "menu": "music.menu.beginning_2.ogg",
    "day": "music.game.subwoofer_lullaby.ogg",
    "night": "music.game.mice_on_venus.ogg",
}
_AUDIO_ASSET_CACHE: dict[str, Path | None] = {}

def _find_audio_asset(filename):
    if filename in _AUDIO_ASSET_CACHE:
        return _AUDIO_ASSET_CACHE[filename]
    root = Path(__file__).resolve().parent
    cwd = Path.cwd()
    for base in (root, cwd):
        for folder in (base, base / "assets", base / "audio", base / "assets" / "audio"):
            candidate = folder / filename
            if candidate.is_file():
                _AUDIO_ASSET_CACHE[filename] = candidate
                return candidate
    _AUDIO_ASSET_CACHE[filename] = None
    return None

def _start_music_track(mode: str, start_volume: float = 0.0) -> bool:
    global _EXTERNAL_MUSIC_MODE, _MUSIC_CURRENT_VOL
    try:
        if not pygame.mixer.get_init():
            pygame.mixer.init()
        track = _find_audio_asset(_EXTERNAL_MUSIC_FILES.get(mode, ""))
        if track is None:
            _EXTERNAL_MUSIC_MODE = ""
            return False
        pygame.mixer.music.stop()
        pygame.mixer.music.load(str(track))
        _MUSIC_CURRENT_VOL = max(0.0, min(1.0, start_volume))
        pygame.mixer.music.set_volume(_MUSIC_CURRENT_VOL)
        pygame.mixer.music.play(-1)
        _EXTERNAL_MUSIC_MODE = mode
        return True
    except (pygame.error, OSError, ValueError):
        _EXTERNAL_MUSIC_MODE = ""
        return False

def _set_external_music(mode: str) -> None:
    """Request a music track; transitions fade smoothly without blocking the game loop."""
    global _EXTERNAL_MUSIC_MODE, _MUSIC_TARGET_MODE, _MUSIC_FADE_STATE, _MUSIC_CURRENT_VOL
    try:
        if not pygame.mixer.get_init():
            pygame.mixer.init()
    except (pygame.error, OSError):
        return
    if not settings.get("music_enabled", True):
        _MUSIC_TARGET_MODE = ""
        _MUSIC_FADE_STATE = "idle"
        _MUSIC_CURRENT_VOL = 0.0
        try:
            if pygame.mixer.music.get_busy():
                pygame.mixer.music.stop()
        except pygame.error:
            pass
        _EXTERNAL_MUSIC_MODE = ""
        return

    target_vol = max(0.0, min(1.0, float(settings.get("music_volume", 0.42))))
    _MUSIC_TARGET_MODE = mode
    try:
        busy = pygame.mixer.music.get_busy()
    except pygame.error:
        busy = False

    if _EXTERNAL_MUSIC_MODE == mode and busy:
        if _MUSIC_FADE_STATE == "idle":
            _MUSIC_CURRENT_VOL = target_vol
            try:
                pygame.mixer.music.set_volume(_MUSIC_CURRENT_VOL)
            except pygame.error:
                pass
        elif _MUSIC_FADE_STATE == "fading_out":
            _MUSIC_FADE_STATE = "fading_in"
        return

    if not busy or not _EXTERNAL_MUSIC_MODE:
        if _start_music_track(mode, 0.0):
            _MUSIC_FADE_STATE = "fading_in"
    else:
        _MUSIC_FADE_STATE = "fading_out"

def tick_music_transition(dt: float) -> None:
    """Non-blocking smooth volume crossfade between menu, day, and night tracks."""
    global _MUSIC_FADE_STATE, _MUSIC_CURRENT_VOL, _EXTERNAL_MUSIC_MODE
    if not pygame.mixer.get_init():
        return
    if not settings.get("music_enabled", True):
        if _EXTERNAL_MUSIC_MODE:
            try:
                pygame.mixer.music.stop()
            except pygame.error:
                pass
            _EXTERNAL_MUSIC_MODE = ""
        _MUSIC_FADE_STATE = "idle"
        return
    target_vol = max(0.0, min(1.0, float(settings.get("music_volume", 0.42))))
    fade_rate = max(0.35, target_vol * 1.4)
    try:
        if _MUSIC_FADE_STATE == "fading_out":
            _MUSIC_CURRENT_VOL = max(0.0, _MUSIC_CURRENT_VOL - fade_rate * dt)
            pygame.mixer.music.set_volume(_MUSIC_CURRENT_VOL)
            if _MUSIC_CURRENT_VOL <= 0.01:
                if _MUSIC_TARGET_MODE and _start_music_track(_MUSIC_TARGET_MODE, 0.0):
                    _MUSIC_FADE_STATE = "fading_in"
                else:
                    pygame.mixer.music.stop()
                    _EXTERNAL_MUSIC_MODE = ""
                    _MUSIC_FADE_STATE = "idle"
        elif _MUSIC_FADE_STATE == "fading_in":
            _MUSIC_CURRENT_VOL = min(target_vol, _MUSIC_CURRENT_VOL + fade_rate * dt)
            pygame.mixer.music.set_volume(_MUSIC_CURRENT_VOL)
            if _MUSIC_CURRENT_VOL >= target_vol - 0.005:
                _MUSIC_CURRENT_VOL = target_vol
                pygame.mixer.music.set_volume(_MUSIC_CURRENT_VOL)
                _MUSIC_FADE_STATE = "idle"
        elif _EXTERNAL_MUSIC_MODE and pygame.mixer.music.get_busy():
            if abs(_MUSIC_CURRENT_VOL - target_vol) > 0.005:
                _MUSIC_CURRENT_VOL = target_vol
                pygame.mixer.music.set_volume(_MUSIC_CURRENT_VOL)
    except pygame.error:
        _MUSIC_FADE_STATE = "idle"

def update_menu_music() -> None:
    _set_external_music("menu")

def update_ambient_music(day_now: bool) -> None:
    _set_external_music("day" if day_now else "night")

SNOWBALL_PROJECTILES = []
SNOWBALL_COOLDOWN = 0.0
SNOWBALL_DAMAGE = 2.5

def _spawn_snowball_particles(wx: float, wy: float) -> None:
    for _ in range(7):
        particles.append({
            "x": float(wx) + random.uniform(-4, 4),
            "y": float(wy) + random.uniform(-4, 4),
            "vx": random.uniform(-110, 110),
            "vy": random.uniform(-150, -25),
            "color": random.choice([(255, 255, 255), (232, 244, 252), (186, 212, 232)]),
            "size": random.choice([2, 3]),
            "life": random.uniform(0.18, 0.36),
        })

def throw_snowball(world_x, world_y):
    global SNOWBALL_COOLDOWN, arm_swing_timer, arm_swing_kind, facing
    if SNOWBALL_COOLDOWN > 0:
        return False
    if not creative_mode and resources.get("snowball", 0) <= 0:
        return False
    start_x = float(player.centerx)
    start_y = float(player.top + 22)
    dx, dy = float(world_x) - start_x, float(world_y) - start_y
    if abs(dx) > 2:
        facing = 1 if dx >= 0 else -1
    length = max(1.0, math.hypot(dx, dy))
    speed = 540.0
    SNOWBALL_PROJECTILES.append({
        "x": start_x + (dx / length) * 14.0,
        "y": start_y + (dy / length) * 14.0,
        "vx": (dx / length) * speed,
        "vy": (dy / length) * speed - 75.0,
        "life": 2.4,
        "from_player": True,
    })
    if not creative_mode:
        resources["snowball"] = max(0, resources.get("snowball", 0) - 1)
        if resources["snowball"] <= 0 and 0 <= selected_slot < len(HOTBAR) and HOTBAR[selected_slot] == "snowball":
            HOTBAR[selected_slot] = None
    SNOWBALL_COOLDOWN = 0.32
    arm_swing_timer, arm_swing_kind = 0.22, "attack"
    play_sound("bow")
    return True

def update_snowball_projectiles(dt):
    global SNOWBALL_COOLDOWN
    SNOWBALL_COOLDOWN = max(0.0, SNOWBALL_COOLDOWN - dt)
    for shot in SNOWBALL_PROJECTILES[:]:
        shot["life"] -= dt
        shot["vy"] += 420.0 * dt
        shot["x"] += shot["vx"] * dt
        shot["y"] += shot["vy"] * dt
        rect = pygame.Rect(int(shot["x"] - 5), int(shot["y"] - 5), 10, 10)
        hit = False
        # Snowballs never damage the player; check alive hostiles only.
        for mob in hostiles:
            if not mob.get("alive", True):
                continue
            mr = pygame.Rect(int(mob["x"]), int(mob["y"]), int(mob["w"]), int(mob["h"]))
            if rect.colliderect(mr):
                mob["hp"] = max(0.0, mob.get("hp", 1.0) - SNOWBALL_DAMAGE)
                mob["hit_flash"] = 0.20
                knock = 1 if shot["vx"] >= 0 else -1
                mob["sub_x"] = max(0.0, min(float(WORLD_W * TILE - mob["w"]), mob["sub_x"] + knock * 10.0))
                mob["vel_y"] = min(mob.get("vel_y", 0.0), -180.0)
                play_sound("hit_earth")
                _spawn_snowball_particles(shot["x"], shot["y"])
                if mob["hp"] <= 0 and mob.get("alive", True):
                    mob["alive"] = False
                    play_sound("item_drop")
                    if mob.get("kind") == "slime":
                        collect_resource("slimeball", {0: 1, 1: 2, 2: 4}.get(int(mob.get("slime_size", 1)), 1))
                        split_slime_after_death(mob)
                    elif mob.get("kind") == "zombie":
                        collect_resource("rotten_flesh", 1)
                    elif mob.get("kind") == "skeleton":
                        collect_resource("bone", 1)
                        collect_resource("arrow", 1)
                    say(f"Defeated {mob.get('kind', 'mob').title()} with a Snowball!", 1.8)
                hit = True
                break
        if not hit:
            tx, ty = int(shot["x"] // TILE), int(shot["y"] // TILE)
            if not in_bounds(tx, ty) or solid_at(tx, ty):
                _spawn_snowball_particles(shot["x"], shot["y"])
                play_sound("hit_earth")
                hit = True
        if hit or shot["life"] <= 0 or shot["x"] < -32 or shot["x"] > WORLD_W * TILE + 32 or shot["y"] > WORLD_H * TILE + 32:
            if shot in SNOWBALL_PROJECTILES:
                SNOWBALL_PROJECTILES.remove(shot)

def draw_snowball_projectiles():
    spr = get_item_icon("snowball", 14)
    for shot in SNOWBALL_PROJECTILES:
        sx, sy = int(shot["x"] - camera_x), int(shot["y"] - camera_y)
        if -20 <= sx <= SCREEN_W + 20 and -20 <= sy <= SCREEN_H + 20:
            if spr is not None:
                screen.blit(spr, (sx - 7, sy - 7))
            else:
                pygame.draw.circle(screen, (245, 250, 255), (sx, sy), 5)


def update_footsteps(dt: float, moving: bool, sprinting: bool, grounded: bool) -> None:
    global _FOOTSTEP_TIMER
    if not moving or not grounded:
        _FOOTSTEP_TIMER = max(0.0, _FOOTSTEP_TIMER - dt)
        return
    _FOOTSTEP_TIMER -= dt
    if _FOOTSTEP_TIMER <= 0.0:
        _FOOTSTEP_TIMER = 0.26 if sprinting else 0.36
        foot_tx = int(player.centerx // TILE)
        foot_ty = int((player.bottom + 2) // TILE)
        ground_block = block_at(foot_tx, foot_ty)
        mat = _block_material(ground_block) if ground_block != AIR else "earth"
        if mat == "torch":
            mat = "earth"
        v = random.randint(0, 1)
        play_sound(f"step_{mat}_{v}")


# ---------------------------------------------------------------------------
# Blocks, Items, Recipes, Durability & UI State
# ---------------------------------------------------------------------------

BLOCKS = {
    AIR:            {"name": "Air",            "color": (0, 0, 0),         "solid": False, "drop": None},
    GRASS:          {"name": "Grass",          "color": (104, 168, 74),    "solid": True,  "drop": DIRT},
    DIRT:           {"name": "Dirt",           "color": (148, 94, 68),     "solid": True,  "drop": DIRT},
    STONE:          {"name": "Stone",          "color": (104, 102, 110),   "solid": True,  "drop": COBBLESTONE},
    WOOD:           {"name": "Oak Wood",       "color": (146, 110, 58),    "solid": True,  "drop": WOOD},
    LEAVES:         {"name": "Oak Leaves",     "color": (74, 122, 76),     "solid": True,  "drop": None},
    TORCH:          {"name": "Torch",          "color": (255, 168, 38),    "solid": False, "drop": TORCH},
    COAL:           {"name": "Coal Ore",       "color": (104, 102, 110),   "solid": True,  "drop": "coal"},
    CRAFTING_TABLE: {"name": "Crafting Table", "color": (186, 148, 88),    "solid": False, "drop": CRAFTING_TABLE},
    COBBLESTONE:    {"name": "Cobblestone",    "color": (104, 102, 110),   "solid": True,  "drop": COBBLESTONE},
    PLANKS:         {"name": "Oak Planks",     "color": (186, 148, 88),    "solid": True,  "drop": PLANKS},
    IRON_ORE:       {"name": "Iron Ore",       "color": (104, 102, 110),   "solid": True,  "drop": "raw_iron"},
    GOLD_ORE:       {"name": "Gold Ore",       "color": (104, 102, 110),   "solid": True,  "drop": "raw_gold"},
    FURNACE:        {"name": "Furnace",        "color": (104, 102, 110),   "solid": False, "drop": FURNACE},
    SAPLING:        {"name": "Oak Sapling",    "color": (74, 122, 76),     "solid": False, "drop": SAPLING},
    CHEST:          {"name": "Chest",          "color": (186, 148, 88),    "solid": False, "drop": CHEST},
    FARMLAND:       {"name": "Farmland",       "color": (116, 68, 48),     "solid": True,  "drop": DIRT},
    WHEAT_CROP:     {"name": "Wheat Crop",     "color": (214, 184, 58),    "solid": False, "drop": None},
    STONE_BRICK:    {"name": "Stone Bricks",   "color": (104, 102, 110),   "solid": True,  "drop": STONE_BRICK},
    SAND:           {"name": "Sand",           "color": (220, 204, 146),   "solid": True,  "drop": SAND},
    SANDSTONE:      {"name": "Sandstone",      "color": (220, 204, 146),   "solid": True,  "drop": SANDSTONE},
    SNOW_BLOCK:     {"name": "Snow Block",     "color": (234, 242, 250),   "solid": True,  "drop": SNOW_BLOCK},
    SNOW_LAYER:     {"name": "Snow Layer",     "color": (234, 242, 250),   "solid": False, "drop": None},
    BIRCH_WOOD:     {"name": "Birch Wood",     "color": (236, 228, 224),   "solid": True,  "drop": BIRCH_WOOD},
    BIRCH_LEAVES:   {"name": "Birch Leaves",   "color": (144, 188, 76),    "solid": True,  "drop": None},
    SPRUCE_WOOD:    {"name": "Spruce Wood",    "color": (102, 66, 38),     "solid": True,  "drop": SPRUCE_WOOD},
    SPRUCE_LEAVES:  {"name": "Spruce Leaves",  "color": (58, 102, 68),     "solid": True,  "drop": None},
    DIAMOND_ORE:    {"name": "Diamond Ore",    "color": (104, 102, 110),   "solid": True,  "drop": "diamond"},
    GLASS:          {"name": "Glass",          "color": (198, 230, 244),   "solid": True,  "drop": None},
    FENCE:          {"name": "Fence",          "color": (186, 148, 88),    "solid": False, "drop": FENCE},
    DOOR_CLOSED:    {"name": "Door",           "color": (186, 148, 88),    "solid": True,  "drop": DOOR_CLOSED},
    DOOR_OPEN:      {"name": "Open Door",      "color": (186, 148, 88),    "solid": False, "drop": DOOR_CLOSED},
    LANTERN:        {"name": "Lantern",        "color": (252, 214, 68),    "solid": False, "drop": LANTERN},
    TALL_GRASS:     {"name": "Tall Grass",     "color": (74, 132, 56),     "solid": False, "drop": None},
    FLOWER:         {"name": "Flower",         "color": (218, 44, 44),     "solid": False, "drop": None},
    CACTUS:         {"name": "Cactus",         "color": (74, 132, 56),     "solid": False, "drop": CACTUS},
    CARROT_CROP:    {"name": "Carrot Crop",    "color": (224, 128, 42),    "solid": False, "drop": None},
    BIRCH_SAPLING:  {"name": "Birch Sapling",  "color": (144, 188, 76),    "solid": False, "drop": BIRCH_SAPLING},
    SPRUCE_SAPLING: {"name": "Spruce Sapling", "color": (58, 102, 68),     "solid": False, "drop": SPRUCE_SAPLING},
    BIRCH_PLANKS:   {"name": "Birch Planks",   "color": (220, 202, 144),   "solid": True,  "drop": BIRCH_PLANKS},
    SPRUCE_PLANKS:  {"name": "Spruce Planks",  "color": (122, 86, 48),     "solid": True,  "drop": SPRUCE_PLANKS},
    BED:            {"name": "Bed",              "color": (190, 72, 72),      "solid": True,  "drop": BED},
    TOMBSTONE:      {"name": "Tombstone",        "color": (142, 148, 158),    "solid": True,  "drop": None},
    WOOD_WALL:      {"name": "Wood Wall",        "color": (132, 98, 58),      "solid": False, "drop": WOOD_WALL},
    STONE_WALL:     {"name": "Stone Wall",       "color": (86, 86, 94),       "solid": False, "drop": STONE_WALL},
    LADDER:         {"name": "Ladder",           "color": (168, 128, 72),     "solid": False, "drop": LADDER},
    FERN:           {"name": "Fern",             "color": (66, 133, 68),      "solid": False, "drop": None},
    BUSH:           {"name": "Bush",             "color": (52, 112, 55),      "solid": False, "drop": None},
    MUSHROOM:       {"name": "Mushroom",         "color": (194, 76, 58),      "solid": False, "drop": None},
    BLUE_FLOWER:    {"name": "Blue Flower",      "color": (75, 126, 214),      "solid": False, "drop": None},
    SHELF_MUSHROOM: {"name": "Shelf Mushroom",   "color": (174, 112, 83),      "solid": False, "drop": None},
    BEE_NEST:       {"name": "Bee Nest",          "color": (174, 132, 61),       "solid": False, "drop": None},
    FALLEN_LOG:     {"name": "Fallen Log",        "color": (112, 77, 47),        "solid": False, "drop": None},
    CAVE_MOSS:      {"name": "Cave Moss",         "color": (58, 116, 78),         "solid": False, "drop": None},
    GLOW_CRYSTAL:   {"name": "Glow Crystal",      "color": (92, 220, 226),         "solid": False, "drop": "glow_crystal"},
    STALACTITE:     {"name": "Stalactite",        "color": (126, 126, 139),        "solid": False, "drop": None},
    STALAGMITE:     {"name": "Stalagmite",        "color": (126, 126, 139),        "solid": False, "drop": None},
    WATER:          {"name": "Water",              "color": (48, 139, 210),         "solid": False, "drop": WATER},
    KELP:           {"name": "Kelp",               "color": (45, 132, 91),          "solid": False, "drop": None},
    CORAL:          {"name": "Coral",              "color": (235, 105, 116),        "solid": False, "drop": None},
    OCEAN_FISH:     {"name": "Ocean Fish",         "color": (244, 174, 87),         "solid": False, "drop": None},
    CAVE_FLOOR:     {"name": "Mossy Cave Stone",   "color": (91, 112, 83),          "solid": True,  "drop": CAVE_FLOOR},
    SUGAR_CANE:     {"name": "Sugar Cane",         "color": (103, 174, 82),         "solid": False, "drop": SUGAR_CANE},
    RAIL:           {"name": "Minecart Rail",      "color": (145, 137, 126),         "solid": False, "drop": RAIL},
}

PLACEABLE = [
    GRASS, DIRT, STONE, COBBLESTONE, STONE_BRICK, SAND, SANDSTONE, SNOW_BLOCK, SNOW_LAYER,
    WOOD, BIRCH_WOOD, SPRUCE_WOOD, PLANKS, BIRCH_PLANKS, SPRUCE_PLANKS,
    LEAVES, BIRCH_LEAVES, SPRUCE_LEAVES,
    SAPLING, BIRCH_SAPLING, SPRUCE_SAPLING,
    TORCH, LANTERN, CRAFTING_TABLE, FURNACE, CHEST, FARMLAND, GLASS, FENCE, DOOR_CLOSED,
    WOOD_WALL, STONE_WALL, LADDER, FLOWER, CACTUS, BED, TOMBSTONE, WATER, CAVE_FLOOR, SUGAR_CANE, RAIL,
]

INVENTORY_BLOCKS = [
    GRASS, DIRT, FARMLAND, COBBLESTONE, STONE_BRICK, STONE, SAND, SANDSTONE, SNOW_BLOCK,
    WOOD, BIRCH_WOOD, SPRUCE_WOOD, PLANKS, BIRCH_PLANKS, SPRUCE_PLANKS,
    WOOD_WALL, STONE_WALL, FENCE, LADDER, DOOR_CLOSED, GLASS, TORCH, LANTERN, WATER,
    COAL, IRON_ORE, GOLD_ORE, DIAMOND_ORE, CRAFTING_TABLE, FURNACE, CHEST, CAVE_FLOOR,
    SAPLING, BIRCH_SAPLING, SPRUCE_SAPLING, FLOWER, CACTUS, BED, SUGAR_CANE, RAIL,
]

RESOURCE_ITEMS = [
    "apple", "stick", "wheat_seeds", "wheat", "carrot", "bread", "empty_bucket", "water_bucket",
    "raw_beef", "cooked_beef", "raw_pork", "cooked_pork", "raw_chicken", "feather", "string", "shield", "leather", "wool", "wool_pink", "wool_black", "wool_brown", "wool_gray", "wool_light_gray", "wool_cyan", "wool_magenta", "wool_yellow", "rotten_flesh", "bone",
    "coal", "iron_ingot", "gold_ingot", "raw_iron", "raw_gold", "diamond", "glow_crystal", "bow", "arrow", "slimeball", "snowball",
    "wooden_shovel", "stone_shovel", "iron_shovel", "golden_shovel", "diamond_shovel",
    "wooden_hoe",
    "wooden_pickaxe", "stone_pickaxe", "iron_pickaxe", "golden_pickaxe", "diamond_pickaxe",
    "wooden_axe", "stone_axe", "iron_axe", "golden_axe", "diamond_axe",
    "wooden_sword", "stone_sword", "iron_sword", "golden_sword", "diamond_sword",
    "leather_cap", "leather_tunic", "leather_leggings", "leather_boots",
    "gold_helmet", "gold_chestplate", "gold_leggings", "gold_boots",
    "iron_helmet", "iron_chestplate", "iron_leggings", "iron_boots",
    "diamond_helmet", "diamond_chestplate", "diamond_leggings", "diamond_boots",
]

HOTBAR = [None for _ in range(HOTBAR_SLOTS)]
tool_durability: dict[str, int] = {}

CHEST_SLOTS = 18
TOMBSTONE_SLOTS = 90
chest_inventories: dict[str, list] = {}
generated_structure_chests: list[tuple[int, int, list]] = []
generated_discovery_sites: list[dict] = []  # retained for old-save compatibility
discovered_sites: set[str] = set()          # retained for old-save compatibility
generated_facades: list[dict] = []
structure_loot_claimed: set[str] = set()
interior_state: dict | None = None
_interior_chest_rect = pygame.Rect(0, 0, 0, 0)
_interior_exit_rect = pygame.Rect(0, 0, 0, 0)
journal_open = False
journal_text = ""
journal_cursor = 0
journal_scroll = 0
journal_select_all = False
_journal_scan_timer = 0.0
_journal_button_rect = pygame.Rect(0, 0, 0, 0)
_journal_close_rect = pygame.Rect(0, 0, 0, 0)
_interior_close_rect = pygame.Rect(0, 0, 0, 0)
_pause_close_rect = pygame.Rect(0, 0, 0, 0)
open_chest_pos: tuple[int, int] | None = None

furnace_state = {
    "pos": None,
    "input": None,
    "fuel": None,
    "output": None,
    "progress": 0.0,
    "burn_left": 0.0,
    "burn_max": 0.0,
}
furnace_inventories: dict[str, dict] = {}
furnace_open = False

ARMOR_SLOTS = ["head", "chest", "legs", "feet"]
armor_slots: dict[str, list | None] = {k: None for k in ARMOR_SLOTS}
offhand_slot: list | None = None
EQUIPPED_SLOT_COUNT = 6
# General accessory rack: deliberately excludes weapons, tools and armor.
GEAR_SLOT_LABELS = ("Charm", "Trinket", "Artifact", "Cape", "Relic", "Accessory")
equipped_slots: list[list | None] = [None for _ in range(EQUIPPED_SLOT_COUNT)]


def _is_weapon_or_tool(item):
    if not isinstance(item, str):
        return False
    return (item == "bow" or item.endswith(("_sword", "_pickaxe", "_axe", "_shovel", "_hoe")))


def gear_slot_for_item(item):
    """Accessory rack accepts non-combat, non-armor items only."""
    if not isinstance(item, str) or _is_weapon_or_tool(item):
        return None
    if armor_slot_for_item(item) is not None or item == "shield":
        return None
    return 0


def get_equipped_gear(slot_index):
    if 0 <= slot_index < len(equipped_slots):
        stack = equipped_slots[slot_index]
        if stack and stack[1] > 0:
            return stack[0]
    return None


def get_equipped_gear_by_kind(kind):
    # No combat tools are drawn from accessory slots.
    return None


def _set_slot_value(container_name, idx, value):
    global offhand_slot
    if container_name.startswith("furnace:"):
        fk = container_name.split(":", 1)[1]
        if fk in ("input", "fuel", "output"):
            furnace_state[fk] = value
            _sync_open_furnace_to_store()
        return
    if container_name.startswith("armor:"):
        ak = container_name.split(":", 1)[1]
        if ak in armor_slots:
            armor_slots[ak] = value
        return
    if container_name == "offhand":
        offhand_slot = value
        return
    lst = get_container_list(container_name)
    if lst is not None and 0 <= idx < len(lst):
        lst[idx] = value


def _can_accept_drag_item(container_name, idx, item):
    # Shields belong only in the defensive offhand slot.
    if item == "shield" and container_name != "offhand":
        return False
    if container_name == "offhand":
        if item != "shield" and item not in LIGHT_ITEMS:
            return False
        return _get_slot_value(container_name, idx) is None
    if container_name == "equipped":
        return (0 <= idx < EQUIPPED_SLOT_COUNT and gear_slot_for_item(item) is not None)

    if container_name in ("craft_output", "furnace:output"):
        return False
    if container_name.startswith("armor:"):
        slot_key = container_name.split(":", 1)[1]
        if armor_slot_for_item(item) != slot_key:
            return False
    target = _get_slot_value(container_name, idx)
    if target is None:
        return True
    return target[0] == item and target[1] < max_stack_for(target[0])


def shift_quick_move(c_name, s_idx):
    if c_name == "craft_output":
        handle_output_slot_click()
        if drag_stack is not None:
            add_item_to_ui_slots(drag_stack[0], drag_stack[1])
            globals()["drag_stack"] = None
            sync_dicts_from_ui_slots()
        return
    sl = _get_slot_value(c_name, s_idx)
    if sl is None or sl[1] <= 0:
        return
    item, cnt = sl[0], sl[1]
    _set_slot_value(c_name, s_idx, None)
    if c_name in ("inv", "hotbar"):
        if open_chest_pos is not None:
            c_slots = get_chest_slots(open_chest_pos[0], open_chest_pos[1])
            rem = cnt
            for c_sl in c_slots:
                if c_sl is not None and c_sl[0] == item and c_sl[1] < max_stack_for(item):
                    take = min(rem, max_stack_for(item) - c_sl[1])
                    c_sl[1] += take
                    rem -= take
            for i in range(len(c_slots)):
                if rem <= 0:
                    break
                if c_slots[i] is None:
                    c_slots[i] = [item, rem]
                    rem = 0
            if rem > 0:
                add_item_to_ui_slots(item, rem)
        elif furnace_open:
            if item in FUEL_ITEMS and furnace_state["fuel"] is None:
                furnace_state["fuel"] = [item, cnt]
            elif item in SMELT_RECIPES and furnace_state["input"] is None:
                furnace_state["input"] = [item, cnt]
            else:
                target_pool = hotbar_stacks if c_name == "inv" else inv_slots
                for i in range(len(target_pool)):
                    if target_pool[i] is None:
                        target_pool[i] = [item, cnt]
                        cnt = 0
                        break
                if cnt > 0:
                    add_item_to_ui_slots(item, cnt)
        else:
            a_slot = armor_slot_for_item(item)
            g_slot = gear_slot_for_item(item)
            if a_slot is not None and armor_slots.get(a_slot) is None and cnt == 1:
                armor_slots[a_slot] = [item, 1]
                cnt = 0
            elif g_slot is not None:
                free_gear = next((i for i, stack in enumerate(equipped_slots) if stack is None or (stack[0] == item and stack[1] < max_stack_for(item))), None)
                if free_gear is not None:
                    if equipped_slots[free_gear] is None:
                        equipped_slots[free_gear] = [item, 1]
                    else:
                        equipped_slots[free_gear][1] += 1
                    cnt -= 1
            else:
                target_pool = hotbar_stacks if c_name == "inv" else inv_slots
                for i in range(len(target_pool)):
                    if target_pool[i] is None:
                        target_pool[i] = [item, cnt]
                        cnt = 0
                        break
            if cnt > 0:
                add_item_to_ui_slots(item, cnt)
    else:
        add_item_to_ui_slots(item, cnt)
    if c_name == "craft":
        update_craft_output()
    sync_dicts_from_ui_slots()
    play_sound("place")


def auto_divide_on_craft_hover(mx, my):
    global drag_stack, craft_auto_divided_slots
    if not pygame.mouse.get_pressed()[0]:
        return
    if drag_stack is None or drag_stack[1] <= 0 or open_chest_pos is not None or furnace_open or not craft_grid:
        return
    item = drag_stack[0]
    mstack = max_stack_for(item)
    for rect, c_name, s_idx in get_ui_hitboxes():
        if c_name == "craft" and rect.collidepoint(mx, my):
            if s_idx in craft_auto_divided_slots or not _can_accept_drag_item("craft", s_idx, item):
                return
            existing = craft_grid[s_idx]
            cap = mstack - (existing[1] if existing is not None else 0)
            if cap <= 0:
                return
            craft_grid[s_idx] = [item, 1] if existing is None else [item, existing[1] + 1]
            drag_stack[1] -= 1
            craft_auto_divided_slots.add(s_idx)
            if drag_stack[1] <= 0:
                drag_stack = None
            update_craft_output()
            sync_dicts_from_ui_slots()
            return


def record_drag_slot_at(mx, my):
    if drag_stack is None or drag_stack[1] <= 0 or not drag_moved:
        return
    for rect, c_name, s_idx in get_ui_hitboxes():
        if rect.collidepoint(mx, my):
            if c_name == "craft":
                return
            key = (c_name, s_idx)
            if key not in drag_visited_slots and _can_accept_drag_item(c_name, s_idx, drag_stack[0]):
                drag_visited_slots.append(key)
            break


def consolidate_matching_stacks(target_container, target_idx):
    global drag_stack, drag_source, drag_visited_slots
    target_slot = _get_slot_value(target_container, target_idx)
    item = target_slot[0] if (target_slot and target_slot[1] > 0) else (drag_stack[0] if (drag_stack and drag_stack[1] > 0) else None)
    if item is None:
        return False
    mstack = max_stack_for(item)
    if mstack <= 1:
        return False
    moved_any = False
    if target_container == "craft":
        lst = craft_grid
        gathered = 0
        if drag_stack and drag_stack[0] == item and drag_stack[1] > 0:
            take = min(drag_stack[1], mstack - gathered)
            gathered += take
            drag_stack[1] -= take
            moved_any = moved_any or take > 0
            if drag_stack[1] <= 0:
                drag_stack = None
                drag_source = None
        if lst[target_idx] and lst[target_idx][0] == item:
            take = min(lst[target_idx][1], mstack - gathered)
            gathered += take
            lst[target_idx][1] -= take
            if lst[target_idx][1] <= 0:
                lst[target_idx] = None
        for i, sl in enumerate(lst):
            if i != target_idx and sl and sl[0] == item and sl[1] > 0:
                take = min(sl[1], mstack - gathered)
                if take > 0:
                    gathered += take
                    sl[1] -= take
                    moved_any = True
                    if sl[1] <= 0:
                        lst[i] = None
                if gathered >= mstack:
                    break
        if gathered > 0:
            if drag_stack is None:
                drag_stack = [item, gathered]
                drag_source = ("craft", target_idx)
                moved_any = True
            elif drag_stack[0] == item:
                put_back = min(gathered, mstack - drag_stack[1])
                drag_stack[1] += put_back
                if gathered - put_back > 0:
                    lst[target_idx] = [item, gathered - put_back]
                moved_any = True
        drag_visited_slots = []
        update_craft_output()
        if moved_any:
            sync_dicts_from_ui_slots()
            play_sound("place")
        return moved_any

    if target_slot is None or target_slot[1] >= mstack:
        return False
    pools = [inv_slots, hotbar_stacks, equipped_slots]
    if open_chest_pos is not None:
        pools.append(get_chest_slots(open_chest_pos[0], open_chest_pos[1]))
    for pool in pools:
        for i, sl in enumerate(pool):
            if sl is not target_slot and sl and sl[0] == item and sl[1] > 0:
                take = min(sl[1], mstack - target_slot[1])
                if take > 0:
                    target_slot[1] += take
                    sl[1] -= take
                    moved_any = True
                    if sl[1] <= 0:
                        pool[i] = None
                if target_slot[1] >= mstack:
                    break
        if target_slot[1] >= mstack:
            break
    drag_visited_slots = []
    if moved_any:
        sync_dicts_from_ui_slots()
        play_sound("place")
    return moved_any


def distribute_drag_stack_evenly(fallback_target=None):
    global drag_stack, drag_source, drag_visited_slots
    if drag_stack is None or drag_stack[1] <= 0:
        drag_stack = None
        drag_source = None
        drag_visited_slots = []
        return
    targets = list(drag_visited_slots)
    if fallback_target is not None and fallback_target not in targets:
        if _can_accept_drag_item(fallback_target[0], fallback_target[1], drag_stack[0]):
            targets.append(fallback_target)
    valid = []
    for c_name, s_idx in targets:
        if _can_accept_drag_item(c_name, s_idx, drag_stack[0]):
            existing = _get_slot_value(c_name, s_idx)
            if c_name in ("offhand", "equipped"):
                cap = 1 if existing is None else 0
            else:
                cap = max_stack_for(drag_stack[0]) - (existing[1] if existing else 0)
            if cap > 0:
                valid.append((c_name, s_idx, cap))
    if not valid:
        return_drag_stack_to_origin()
        return
    total = drag_stack[1]
    n = len(valid)
    base, rem = total // n, total % n
    craft_touched = False
    for i, (c_name, s_idx, cap) in enumerate(valid):
        if drag_stack[1] <= 0:
            break
        give = min(base + (1 if i < rem else 0), cap, drag_stack[1])
        if give <= 0:
            continue
        existing = _get_slot_value(c_name, s_idx)
        _set_slot_value(c_name, s_idx, [drag_stack[0], give] if existing is None else [existing[0], existing[1] + give])
        drag_stack[1] -= give
        if c_name == "craft":
            craft_touched = True
    if drag_stack[1] <= 0:
        drag_stack = None
        drag_source = None
    else:
        return_drag_stack_to_origin()
    drag_visited_slots = []
    if craft_touched:
        update_craft_output()
    sync_dicts_from_ui_slots()


def drop_stack_onto_slot(container_name, idx):
    global drag_stack, drag_source, drag_visited_slots
    if drag_stack is None or drag_stack[1] <= 0:
        drag_stack = None
        drag_source = None
        drag_visited_slots = []
        return
    if container_name == "craft_output":
        return
    if container_name == "furnace:output":
        target = _get_slot_value(container_name, idx)
        if target is not None and target[0] == drag_stack[0]:
            space = max_stack_for(target[0]) - target[1]
            moved = min(drag_stack[1], space)
            target[1] += moved
            drag_stack[1] -= moved
            if drag_stack[1] <= 0:
                drag_stack = None
                drag_source = None
        sync_dicts_from_ui_slots()
        return

    if not _can_accept_drag_item(container_name, idx, drag_stack[0]):
        if container_name.startswith("armor:"):
            slot_key = container_name.split(":", 1)[1]
            say(f"Only {slot_key} armour fits in that slot!", 1.6)
        elif container_name == "offhand":
            say("Only a shield or light source fits in the offhand.", 1.6)
        elif container_name == "equipped":
            say("Accessory slots cannot hold weapons, tools, armor or shields.", 1.6)
        return_drag_stack_to_origin()
        return
    target = _get_slot_value(container_name, idx)
    if target is not None and container_name in ("offhand", "equipped") and drag_stack[1] > 1 and target[0] != drag_stack[0]:
        say("Remove the equipped item before swapping a stack into this slot.", 1.6)
        return_drag_stack_to_origin()
        return
    if target is None:
        if container_name in ("offhand", "equipped"):
            _set_slot_value(container_name, idx, [drag_stack[0], 1])
            drag_stack[1] -= 1
            if drag_stack[1] <= 0:
                drag_stack = None
                drag_source = None
            else:
                return_drag_stack_to_origin()
        else:
            _set_slot_value(container_name, idx, [drag_stack[0], drag_stack[1]])
            drag_stack = None
            drag_source = None
    elif target[0] == drag_stack[0]:
        space = max_stack_for(target[0]) - target[1]
        if space > 0:
            moved = min(drag_stack[1], space)
            target[1] += moved
            drag_stack[1] -= moved
        if drag_stack[1] <= 0:
            drag_stack = None
            drag_source = None
    else:
        _set_slot_value(container_name, idx, [drag_stack[0], drag_stack[1]])
        drag_stack = [target[0], target[1]]
        drag_source = (container_name, idx)
    drag_visited_slots = []
    if container_name == "craft":
        update_craft_output()
    sync_dicts_from_ui_slots()


def return_drag_stack_to_origin():
    global drag_stack, drag_source, drag_visited_slots, craft_auto_divided_slots
    if drag_stack is None or drag_stack[1] <= 0:
        drag_stack = None
        drag_source = None
        drag_visited_slots = []
        craft_auto_divided_slots = set()
        return
    if drag_source is not None:
        src_name, src_idx = drag_source
        existing = _get_slot_value(src_name, src_idx)
        if existing is None:
            _set_slot_value(src_name, src_idx, [drag_stack[0], drag_stack[1]])
            drag_stack = None
            drag_source = None
            drag_visited_slots = []
            craft_auto_divided_slots = set()
            if src_name == "craft":
                update_craft_output()
            sync_dicts_from_ui_slots()
            return
        if existing[0] == drag_stack[0]:
            space = max_stack_for(existing[0]) - existing[1]
            moved = min(drag_stack[1], space)
            existing[1] += moved
            drag_stack[1] -= moved
            if drag_stack[1] <= 0:
                drag_stack = None
                drag_source = None
                drag_visited_slots = []
                craft_auto_divided_slots = set()
                if src_name == "craft":
                    update_craft_output()
                sync_dicts_from_ui_slots()
                return
    add_item_to_ui_slots(drag_stack[0], drag_stack[1])
    drag_stack = None
    drag_source = None
    drag_visited_slots = []
    craft_auto_divided_slots = set()
    sync_dicts_from_ui_slots()


def handle_output_slot_click():
    global drag_stack, drag_source, craft_output
    if craft_output is None or craft_output[1] <= 0:
        return
    out_item, out_cnt = craft_output[0], craft_output[1]
    mstack = max_stack_for(out_item)
    if drag_stack is not None:
        if drag_stack[0] != out_item or drag_stack[1] + out_cnt > mstack:
            return
        drag_stack[1] += out_cnt
    else:
        drag_stack = [out_item, out_cnt]
        drag_source = None
    if is_tool_item(out_item):
        ensure_tool_durability(out_item, force_full=True)
    consume_crafting_ingredients()
    play_sound("craft")
    say(f"Crafted {item_label(out_item)} x{out_cnt}")
    sync_dicts_from_ui_slots()


def solid_at(tx, ty):
    b = block_at(tx, ty)
    if b in NON_SOLID_SCENERY:
        return False
    return BLOCKS[b]["solid"]


def player_tile_center():
    return (int(player.centerx // TILE), int(player.centery // TILE))


def screen_to_world(mx, my):
    """Convert display coordinates into world coordinates at gameplay zoom."""
    zoom = max(0.01, float(GAMEPLAY_ZOOM))
    return camera_x + mx / zoom, camera_y + my / zoom


def target_tile():
    mx, my = pygame.mouse.get_pos()
    wx, wy = screen_to_world(mx, my)
    return int(wx // TILE), int(wy // TILE)


def within_reach(tx, ty):
    px, py = player.center
    return math.hypot(px - (tx * TILE + TILE / 2), py - (ty * TILE + TILE / 2)) <= REACH


def has_mining_line_of_sight(tx, ty):
    start_x, start_y = player.center
    end_x, end_y = tx * TILE + TILE / 2, ty * TILE + TILE / 2
    dist = math.hypot(end_x - start_x, end_y - start_y)
    steps = max(1, math.ceil(dist / 6))
    for step in range(1, steps):
        f = step / steps
        stx = int((start_x + (end_x - start_x) * f) // TILE)
        sty = int((start_y + (end_y - start_y) * f) // TILE)
        if (stx, sty) != (tx, ty) and in_bounds(stx, sty) and solid_at(stx, sty) and block_at(stx, sty) != BED:
            return False
    return True


def is_fence_at(tx: int, ty: int) -> bool:
    return in_bounds(tx, ty) and (tree_layer[ty][tx] == FENCE or world[ty][tx] == FENCE)


def is_ladder_at(tx: int, ty: int) -> bool:
    return in_bounds(tx, ty) and (tree_layer[ty][tx] == LADDER or world[ty][tx] == LADDER)


def player_in_water(rect: pygame.Rect) -> bool:
    left = max(0, rect.left // TILE)
    right = min(WORLD_W - 1, (rect.right - 1) // TILE)
    top = max(0, rect.top // TILE)
    bottom = min(WORLD_H - 1, (rect.bottom - 1) // TILE)
    for ty in range(top, bottom + 1):
        for tx in range(left, right + 1):
            if world[ty][tx] == WATER or tree_layer[ty][tx] == WATER:
                if rect.colliderect(pygame.Rect(tx * TILE, ty * TILE, TILE, TILE)):
                    return True
    return False



def rect_touches_water(rect: pygame.Rect) -> bool:
    left = max(0, rect.left // TILE)
    right = min(WORLD_W - 1, (rect.right - 1) // TILE)
    top = max(0, rect.top // TILE)
    bottom = min(WORLD_H - 1, (rect.bottom - 1) // TILE)
    for ty in range(top, bottom + 1):
        for tx in range(left, right + 1):
            if world[ty][tx] == WATER or tree_layer[ty][tx] == WATER:
                if rect.colliderect(pygame.Rect(tx * TILE, ty * TILE, TILE, TILE)):
                    return True
    return False


def _entity_water_ahead(rect: pygame.Rect, direction: int) -> bool:
    """Check the next step and feet area so land mobs turn before entering water."""
    if direction == 0:
        return False
    probe = rect.move(direction * max(6, TILE // 2), 0)
    return rect_touches_water(probe)


def _entity_water_escape_direction(rect: pygame.Rect, preferred: int = 1) -> int:
    """Find the nearest dry horizontal column for a land entity caught in water."""
    preferred = 1 if preferred >= 0 else -1
    for distance in range(1, 9):
        for direction in (preferred, -preferred):
            probe = rect.move(direction * distance * (TILE // 2), 0)
            if probe.left < 0 or probe.right >= WORLD_W * TILE:
                continue
            if not rect_touches_water(probe):
                return direction
    return preferred


DROWNING_GRACE_SECONDS = 5.0
DROWNING_DAMAGE_INTERVAL = 2.0
drowning_timer = 0.0
drowning_damage_timer = 0.0


def update_drowning(dt: float) -> None:
    global drowning_timer, drowning_damage_timer
    if creative_mode or game_over:
        drowning_timer = 0.0
        drowning_damage_timer = 0.0
        return
    # Minecraft-style drowning: only the head region matters. Water around
    # the legs or torso does not start the drowning timer.
    head_height = max(8, min(player.height // 3, 22))
    head_rect = pygame.Rect(player.left + max(1, player.width // 5),
                            player.top, max(2, player.width * 3 // 5), head_height)
    if player_in_water(head_rect):
        drowning_timer += dt
        if drowning_timer >= DROWNING_GRACE_SECONDS:
            drowning_damage_timer += dt
            if drowning_damage_timer >= DROWNING_DAMAGE_INTERVAL:
                drowning_damage_timer = 0.0
                apply_player_damage(2.0, "You're drowning!")
    else:
        drowning_timer = 0.0
        drowning_damage_timer = 0.0


def player_on_ladder(rect: pygame.Rect) -> bool:
    probe = pygame.Rect(rect.centerx - 6, rect.top + 4, 12, max(8, rect.height - 6))
    left = max(0, probe.left // TILE)
    right = min(WORLD_W - 1, (probe.right - 1) // TILE)
    top = max(0, probe.top // TILE)
    bottom = min(WORLD_H - 1, (probe.bottom - 1) // TILE)
    for ty in range(top, bottom + 1):
        for tx in range(left, right + 1):
            if is_ladder_at(tx, ty):
                return True
    return False


def colliding_tiles(rect, include_fences: bool = False):
    left = max(0, rect.left // TILE)
    right = min(WORLD_W - 1, (rect.right - 1) // TILE)
    top = max(0, rect.top // TILE)
    bottom = min(WORLD_H - 1, (rect.bottom - 1) // TILE)
    hits = []
    for ty in range(top, bottom + 1):
        for tx in range(left, right + 1):
            blocked = solid_at(tx, ty)
            if not blocked and include_fences:
                # Fences act as a 1.5-block containment barrier for animals so they
                # cannot jump over or squeeze through corners of enclosed pens.
                if is_fence_at(tx, ty) or (in_bounds(tx, ty + 1) and is_fence_at(tx, ty + 1)):
                    blocked = True
            if blocked:
                tr = pygame.Rect(tx * TILE, ty * TILE, TILE, TILE)
                if rect.colliderect(tr):
                    hits.append(tr)
    return hits


def spawn_block_particles(tx, ty, block):
    tex = block_texture(block)
    cx, cy = tx * TILE + TILE // 2, ty * TILE + TILE // 2
    for _ in range(10):
        col = tex.get_at((random.randint(2, 29), random.randint(2, 29)))[:3]
        particles.append({
            "x": cx + random.uniform(-10, 10),
            "y": cy + random.uniform(-10, 10),
            "vx": random.uniform(-95, 95),
            "vy": random.uniform(-190, -50),
            "color": col,
            "size": random.choice([3, 4]),
            "life": random.uniform(0.28, 0.55),
        })


def update_particles(dt):
    global particles
    alive = []
    for p in particles:
        p["x"] += p["vx"] * dt
        p["vy"] += 950.0 * dt
        p["y"] += p["vy"] * dt
        p["life"] -= dt
        if p["life"] > 0:
            alive.append(p)
    particles = alive


_LEAF_DECAY_TIMER = 0.0


def _has_log_support(tx, ty):
    for dy in range(-4, 5):
        for dx in range(-4, 5):
            if abs(dx) + abs(dy) > 4:
                continue
            nx, ny = tx + dx, ty + dy
            if in_bounds(nx, ny) and (world[ny][nx] in WOOD_BLOCKS or tree_layer[ny][nx] in WOOD_BLOCKS):
                return True
    return False




_FALLING_SAND_TIMER = 0.0

_WATER_FLOW_TIMER = 0.0
_WATER_FLOW_TICK = 0
_WATER_MAX_TILES = 720  # bounded active fluid cells; static ocean tiles do not consume this budget
_WATER_FLOW_LEVELS = {}
_WATER_SOURCE_TILES = set()
_WATER_WORLD_ID = None


def _water_surface_allowed(tx: int, ty: int) -> bool:
    """Water may flow anywhere in the loaded world, including open caves."""
    return in_bounds(tx, ty)


def _water_blocked(tx: int, ty: int) -> bool:
    if not in_bounds(tx, ty):
        return True
    world_block = world[ty][tx]
    tree_block = tree_layer[ty][tx]
    world_open = world_block in (AIR, WATER) or world_block in PLANT_BLOCKS
    tree_open = tree_block in (AIR, WATER) or tree_block in PLANT_BLOCKS
    return not world_open or not tree_open


def _water_clear_flora(tx: int, ty: int) -> None:
    """Water displaces plants and small scenery in either foreground layer."""
    if not in_bounds(tx, ty):
        return
    for layer in (world, tree_layer):
        plant = layer[ty][tx]
        if plant in PLANT_BLOCKS:
            layer[ty][tx] = AIR
            crop_growth.pop((tx, ty), None)
            drop = BLOCKS.get(plant, {}).get("drop")
            if plant in (WHEAT_CROP, CARROT_CROP):
                # Flooded crops are destroyed rather than harvested at maturity.
                continue
            if drop is not None:
                if isinstance(drop, int):
                    collect_block(drop)
                else:
                    collect_resource(drop, 1)


def _water_is_ocean(tx: int) -> bool:
    return 0 <= tx < len(biome_map) and biome_map[tx] == "ocean"


def update_water_flow(dt: float) -> None:
    """Bounded Minecraft-style fluid flow.

    One source is retained per connected saved-water body (rather than making
    every saved tile a source). Flow falls first, then spreads up to seven cells
    over supported ground. Flow cells are rebuilt at a modest fixed interval,
    and the active-cell cap prevents fluid simulation from becoming a frame spike.
    """
    global _WATER_FLOW_TIMER, _WATER_FLOW_TICK, _WATER_FLOW_LEVELS, _WATER_SOURCE_TILES, _WATER_WORLD_ID
    if not world:
        return
    from collections import deque
    if _WATER_WORLD_ID != id(world):
        _WATER_WORLD_ID = id(world)
        _WATER_FLOW_LEVELS = {}
        _WATER_SOURCE_TILES = set()
        _WATER_FLOW_TIMER = 0.0
        # Migrate old saves safely: each connected non-ocean water body gets
        # one source, not one source per tile. This prevents old puddles from
        # turning into hundreds of overlapping independent floods.
        water_cells = {(x, y) for y, row in enumerate(world) for x, b in enumerate(row)
                       if b == WATER and not _water_is_ocean(x)}
        while water_cells:
            # Any deterministic seed is sufficient; component connectivity,
            # not scan order, determines the migrated source body.
            seed = next(iter(water_cells))
            component = {seed}
            q = deque([seed])
            water_cells.remove(seed)
            while q:
                cx, cy = q.popleft()
                for nb in ((cx-1, cy), (cx+1, cy), (cx, cy-1), (cx, cy+1)):
                    if nb in water_cells:
                        water_cells.remove(nb)
                        component.add(nb)
                        q.append(nb)
            # Choose a topmost cell near the component's horizontal centre.
            top_y = min(y for _, y in component)
            top_cells = [pt for pt in component if pt[1] == top_y]
            center_x = sum(x for x, _ in component) / len(component)
            source = min(top_cells, key=lambda pt: abs(pt[0] - center_x))
            _WATER_SOURCE_TILES.add(source)
        # The natural ocean remains a static source body. Seed only its
        # land-facing surface edge so it can spill onto shore without simulating
        # the entire ocean column on every fluid update.
        for x in range(WORLD_W - 1):
            if _water_is_ocean(x) and not _water_is_ocean(x + 1):
                for y in range(min(28, WORLD_H - 1)):
                    if world[y][x] == WATER:
                        _WATER_SOURCE_TILES.add((x, y))
                        break
    _WATER_FLOW_TIMER += max(0.0, min(float(dt), 0.1))
    if _WATER_FLOW_TIMER < 0.18:
        return
    _WATER_FLOW_TIMER = 0.0
    _WATER_FLOW_TICK += 1

    _WATER_SOURCE_TILES = {pt for pt in _WATER_SOURCE_TILES
                           if in_bounds(*pt) and world[pt[1]][pt[0]] == WATER}
    # A source that has been removed invalidates its dependent flow on this tick.
    water_count = len(_WATER_SOURCE_TILES)
    levels = {pt: 0 for pt in _WATER_SOURCE_TILES if _water_surface_allowed(*pt)}
    q = deque(levels.keys())
    cap = _WATER_MAX_TILES
    while q and len(levels) < cap:
        x, y = q.popleft()
        level = levels[(x, y)]
        if _water_is_ocean(x):
            # The sea itself stays static. Its edge may feed one adjacent land
            # cell, where normal falling/spreading rules take over.
            nx = x + 1
            if nx < WORLD_W - 1 and not _water_is_ocean(nx) and not _water_blocked(nx, y):
                dest = (nx, y)
                if dest not in levels:
                    levels[dest] = 1
                    q.append(dest)
            continue
        below = (x, y + 1)
        can_fall = y + 1 < WORLD_H - 1 and not _water_blocked(*below)
        if can_fall:
            if below not in levels:
                levels[below] = level
                q.append(below)
            continue
        if level >= 7:
            continue
        # Sideways flow only advances across supported cells. A side cell with
        # open space below will fall on its next queue visit.
        for dx in (-1, 1):
            nx = x + dx
            dest = (nx, y)
            if nx <= 0 or nx >= WORLD_W - 1 or _water_is_ocean(nx):
                continue
            if _water_blocked(nx, y) or dest in levels:
                continue
            levels[dest] = level + 1
            q.append(dest)

    # Remove only previously simulated flow. Permanent source tiles remain.
    old_flow = set(_WATER_FLOW_LEVELS) - _WATER_SOURCE_TILES
    changed = False
    for x, y in old_flow:
        if (x, y) not in levels and in_bounds(x, y) and world[y][x] == WATER:
            world[y][x] = AIR
            changed = True
    new_flow = {}
    for (x, y), level in levels.items():
        if world[y][x] == AIR or world[y][x] in PLANT_BLOCKS:
            _water_clear_flora(x, y)
            if tree_layer[y][x] != AIR and tree_layer[y][x] not in PLANT_BLOCKS:
                continue
            world[y][x] = WATER
            changed = True
        if world[y][x] == WATER:
            new_flow[(x, y)] = level
    _WATER_FLOW_LEVELS = new_flow
    if changed:
        mark_map_dirty()


def update_falling_sand(dt=0.0):
    """Update nearby falling sand at a short fixed interval instead of scanning the whole world every frame."""
    global _FALLING_SAND_TIMER
    _FALLING_SAND_TIMER += max(0.0, dt)
    if _FALLING_SAND_TIMER < 0.14:
        return
    _FALLING_SAND_TIMER = 0.0
    min_x = max(1, int(camera_x // TILE) - 2)
    max_x = min(WORLD_W - 2, int((camera_x + SCREEN_W) // TILE) + 2)
    min_y = max(1, int(camera_y // TILE) - 2)
    max_y = min(WORLD_H - 2, int((camera_y + SCREEN_H) // TILE) + 2)
    moved = False
    for ty in range(max_y, min_y - 1, -1):
        row, below = world[ty], world[ty + 1]
        for tx in range(min_x, max_x + 1):
            if row[tx] == SAND and below[tx] == AIR:
                below[tx] = SAND
                row[tx] = AIR
                moved = True
    if moved:
        mark_map_dirty()


def update_leaf_decay(dt):
    global _LEAF_DECAY_TIMER
    _LEAF_DECAY_TIMER += dt
    if _LEAF_DECAY_TIMER < 0.65:
        return
    _LEAF_DECAY_TIMER = 0.0
    ptx, pty = player_tile_center()
    min_x, max_x = max(0, ptx - 48), min(WORLD_W, ptx + 49)
    min_y, max_y = max(0, pty - 32), min(WORLD_H, pty + 33)
    # Build a compact support mask once per decay tick. The old implementation
    # searched a 9x9 diamond around every leaf (hundreds of thousands of checks
    # in dense forests), which caused periodic frame spikes.
    log_positions = []
    for ty in range(max(0, min_y-4), min(WORLD_H, max_y+4)):
        for tx in range(max(0, min_x-4), min(WORLD_W, max_x+4)):
            if world[ty][tx] in WOOD_BLOCKS or tree_layer[ty][tx] in WOOD_BLOCKS:
                log_positions.append((tx, ty))
    supported_tiles = set()
    for lx, ly in log_positions:
        for dy in range(-4, 5):
            span = 4 - abs(dy)
            for dx in range(-span, span + 1):
                nx, ny = lx + dx, ly + dy
                if min_x <= nx < max_x and min_y <= ny < max_y:
                    supported_tiles.add((nx, ny))
    candidates = []
    for ty in range(min_y, max_y):
        for tx in range(min_x, max_x):
            b = (tree_canopy_layer[ty][tx] if tree_canopy_layer[ty][tx] in LEAVES_BLOCKS
                 else (tree_layer[ty][tx] if tree_layer[ty][tx] in LEAVES_BLOCKS
                       else (world[ty][tx] if world[ty][tx] in LEAVES_BLOCKS else None)))
            if b is not None and (tx, ty) not in supported_tiles:
                candidates.append((tx, ty, b))
    if not candidates:
        return
    for tx, ty, b in random.sample(candidates, min(len(candidates), max(1, len(candidates) // 10))):
        if random.random() < 0.45:
            spawn_block_particles(tx, ty, b)
            play_sound("break_leaves")
            if tree_canopy_layer[ty][tx] in LEAVES_BLOCKS:
                tree_canopy_layer[ty][tx] = AIR
            elif tree_layer[ty][tx] in LEAVES_BLOCKS:
                tree_layer[ty][tx] = AIR
            elif world[ty][tx] in LEAVES_BLOCKS:
                set_block(tx, ty, AIR)
            roll = random.random()
            if roll < 0.14:
                sap_drop = BIRCH_SAPLING if b == BIRCH_LEAVES else (SPRUCE_SAPLING if b == SPRUCE_LEAVES else SAPLING)
                collect_block(sap_drop)
            elif roll < 0.25:
                collect_resource("apple", 1)
            elif roll < 0.40:
                collect_resource("stick", 1)


def move_player(dt):
    global player_sub_x, player_sub_y, player_vel_x, player_vel_y
    global on_ground, facing, health, hunger, player_anim_time, fall_start_y, was_airborne
    global auto_jump_cooldown
    auto_jump_cooldown = max(0.0, auto_jump_cooldown - dt)

    keys = pygame.key.get_pressed()
    direction = (1 if (keys[pygame.K_d] or keys[pygame.K_RIGHT]) else 0) - (1 if (keys[pygame.K_a] or keys[pygame.K_LEFT]) else 0)
    sprinting = (keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT]) and hunger > 12.0
    movement_speed = SPRINT_SPEED if sprinting else MOVE_SPEED
    in_water = player_in_water(player)
    if in_water:
        movement_speed *= 0.58
    if hunger <= 0.0:
        movement_speed *= 0.80
    player_vel_x = direction * movement_speed

    if direction:
        player_anim_time += dt * (13.0 if sprinting else 8.2)
        facing = direction
    else:
        player_anim_time += dt * 1.6

    # Test the destination before committing horizontal movement. The old
    # implementation first moved the player into the obstacle, then tested a
    # raised copy; this could leave the real collision rectangle embedded in
    # the block and cause repeated snap/jump oscillation.
    old_x = player_sub_x
    target_x = max(0.0, min(float(WORLD_W * TILE - player.width), old_x + player_vel_x * dt))
    player_sub_x = target_x
    player.x = round(player_sub_x)
    horizontal_hits = colliding_tiles(player)
    if horizontal_hits and direction and auto_jump_enabled and on_ground and auto_jump_cooldown <= 0.0:
        step_probe = player.copy()
        step_probe.y -= TILE
        # A one-block step is climbable only when the whole player hitbox has
        # headroom at the destination. Keep the destination X; never leave the
        # live player embedded in the obstacle while the jump is underway.
        if not colliding_tiles(step_probe):
            # Start a normal jump from the player's current floor position.
            # Do not teleport the live rectangle upward: horizontal collision
            # resolution keeps the player safely against the obstacle for this
            # frame, and the next physics frames carry them over it.
            player_vel_y = -JUMP_SPEED * 0.82
            on_ground = False
            was_airborne = True
            fall_start_y = player.bottom
            auto_jump_cooldown = 0.48
            play_sound("jump")
        else:
            # No headroom: stop at the old safe X and let ordinary collision
            # resolution handle the wall rather than jittering against it.
            player_sub_x = old_x
            player.x = round(old_x)
            horizontal_hits = []
    for hit in horizontal_hits:
        if player_vel_x > 0:
            player.right = hit.left
            player_sub_x = float(player.x)
        elif player_vel_x < 0:
            player.left = hit.right
            player_sub_x = float(player.x)

    if not on_ground and not was_airborne:
        fall_start_y = player.bottom
        was_airborne = True

    climb_up = bool(keys[pygame.K_w] or keys[pygame.K_UP] or keys[pygame.K_SPACE])
    climb_down = bool(keys[pygame.K_s] or keys[pygame.K_DOWN])
    foot_tx = max(0, min(WORLD_W - 1, int(player.centerx // TILE)))
    foot_ty = max(0, min(WORLD_H - 1, int((player.bottom + 2) // TILE)))
    on_ladder = player_on_ladder(player) or (climb_down and is_ladder_at(foot_tx, foot_ty))

    if creative_mode:
        # Minecraft-style free flight: Space/W rises, Shift/S descends.
        vertical = (1 if (keys[pygame.K_SPACE] or keys[pygame.K_w]) else 0) - (1 if (keys[pygame.K_LSHIFT] or keys[pygame.K_s]) else 0)
        player_vel_y = -vertical * movement_speed
        candidate_y = player.copy()
        candidate_y.y += round(player_vel_y * dt)
        if not colliding_tiles(candidate_y):
            player_sub_y = float(candidate_y.y)
            player.y = candidate_y.y
        on_ground = False
        was_airborne = False
    elif on_ladder:
        CLIMB_SPEED = 185.0
        if climb_up and not climb_down:
            player_vel_y = -CLIMB_SPEED
        elif climb_down and not climb_up:
            player_vel_y = CLIMB_SPEED
        else:
            player_vel_y = 0.0
        player_sub_y = max(0.0, min(float(WORLD_H * TILE - player.height), player_sub_y + player_vel_y * dt))
        player.y = round(player_sub_y)
        on_ground = False
        for hit in colliding_tiles(player):
            if player_vel_y > 0:
                player.bottom = hit.top
                player_sub_y = float(player.y)
                player_vel_y = 0.0
                on_ground = True
            elif player_vel_y < 0:
                player.top = hit.bottom
                player_sub_y = float(player.y)
                player_vel_y = 0.0
        # Climbing safely resets fall tracking so ladders prevent fall damage.
        fall_start_y = player.bottom
        was_airborne = False
    elif in_water:
        if climb_up and not climb_down:
            player_vel_y = max(-205.0, player_vel_y - 720.0 * dt)
        elif climb_down and not climb_up:
            player_vel_y = min(205.0, player_vel_y + 620.0 * dt)
        else:
            # Water resistance damps momentum while buoyancy gently counters
            # gravity, producing a controllable float rather than a hard fall.
            player_vel_y *= max(0.0, 1.0 - 3.8 * dt)
            player_vel_y = min(105.0, player_vel_y + 135.0 * dt)
        player_sub_y += player_vel_y * dt
        player.y = round(player_sub_y)
        on_ground = False
        for hit in colliding_tiles(player):
            if player_vel_y > 0:
                player.bottom = hit.top
                player_sub_y = float(player.y)
                player_vel_y = 0.0
                on_ground = True
            elif player_vel_y < 0:
                player.top = hit.bottom
                player_sub_y = float(player.y)
                player_vel_y = 0.0
        fall_start_y = player.bottom
        was_airborne = False
    else:
        player_vel_y = min(player_vel_y + GRAVITY * dt, 1250.0)
        player_sub_y += player_vel_y * dt
        player.y = round(player_sub_y)
        on_ground = False
        for hit in colliding_tiles(player):
            if player_vel_y > 0:
                player.bottom = hit.top
                player_sub_y = float(player.y)
                player_vel_y = 0.0
                on_ground = True
                if was_airborne:
                    fallen = max(0, player.bottom - fall_start_y)
                    if fallen > FALL_DAMAGE_START:
                        dmg = (fallen - FALL_DAMAGE_START) / TILE * FALL_DAMAGE_PER_TILE
                        apply_player_damage(dmg, "Hard landing!")
                    was_airborne = False
            elif player_vel_y < 0:
                player.top = hit.bottom
                player_sub_y = float(player.y)
                player_vel_y = 0.0

    if player_placed_cacti and attack_cooldown <= 0:
        p_check = player.inflate(4, 2)
        for ty in range(max(0, p_check.top // TILE - 1), min(WORLD_H, p_check.bottom // TILE + 2)):
            for tx in range(max(0, p_check.left // TILE - 1), min(WORLD_W, p_check.right // TILE + 2)):
                if (tx, ty) in player_placed_cacti and tree_layer[ty][tx] == CACTUS:
                    if p_check.colliderect(pygame.Rect(tx * TILE, ty * TILE, TILE, TILE)):
                        apply_player_damage(4.0, "Pricked by placed cactus!")
                        break
            else:
                continue
            break

    update_footsteps(dt, direction != 0, sprinting, on_ground)


def get_armor_reduction() -> float:
    reduction = 0.0
    for a_key in ARMOR_SLOTS:
        sl = armor_slots.get(a_key)
        if sl and sl[1] > 0:
            name = sl[0]
            reduction += ARMOR_DEFENSE.get(name, 0.0)
    return min(0.70, reduction)


def apply_player_damage(raw_dmg: float, reason: str = ""):
    global health, game_over, attack_cooldown, damage_flash_timer
    if game_over or creative_mode:
        return
    reduction = get_armor_reduction()
    if get_offhand_item() == "shield":
        reduction = min(0.72, reduction + 0.35)
    final_dmg = max(1.0, raw_dmg * (1.0 - reduction))
    if reduction > 0.0:
        for a_key in ARMOR_SLOTS:
            sl = armor_slots.get(a_key)
            if sl and sl[1] > 0 and is_tool_item(sl[0]):
                damage_tool(sl[0], 1)
    health = max(0.0, health - final_dmg)
    damage_flash_timer = 0.42
    attack_cooldown = max(attack_cooldown, 0.35)
    play_sound("hurt")
    if reason:
        say(f"{reason} (-{int(round(final_dmg))} HP)", 1.8)
    if health <= 0.0:
        handle_player_death()


def handle_player_death():
    global game_over, offhand_slot, equipped_slots, armor_slots, craft_grid, tombstone_page
    # Inventory/resource dictionaries are the authoritative totals while the UI is closed;
    # equipment and offhand contents are already included in those totals.
    game_over = True
    if settings.get("hardcore", False):
        say("HARDCORE: This world has ended. Load an earlier backup or create a new world.", 999)
        return
    if creative_mode:
        say("Creative mode: you keep your inventory. Press R to respawn.", 999)
        return
    gtx = max(1, min(WORLD_W - 3, int(player.centerx // TILE)))
    gty = max(2, min(WORLD_H - 2, int(player.bottom // TILE)))
    # Find a safe nearby air tile for the gravestone; never overwrite terrain.
    candidates = [(gtx, gty - 1), (gtx, gty - 2), (gtx + 1, gty - 1), (gtx - 1, gty - 1)]
    grave = next(((x, y) for x, y in candidates if in_bounds(x, y) and block_at(x, y) == AIR and solid_at(x, y + 1)), None)
    if grave is None:
        say("You died! There was no safe place for a tombstone. Your items remain in your inventory.", 999)
        return
    gx, gy = grave
    tombstone_page = 0
    set_block(gx, gy, TOMBSTONE)
    slots = get_chest_slots(gx, gy)
    for i in range(len(slots)):
        slots[i] = None
    carried = []
    for b, cnt in inventory.items():
        if cnt > 0:
            carried.append([b, int(cnt)])
    for r_k, cnt in resources.items():
        if cnt > 0:
            carried.append([r_k, int(cnt)])
    for stack in hotbar_stacks:
        if stack is not None and stack[1] > 0:
            carried.append([stack[0], int(stack[1])])
    # Deduplicate stacks from the synchronized inventory dictionaries + UI mirrors.
    merged = {}
    for item, count in carried:
        merged[item] = max(merged.get(item, 0), count)
    idx = 0
    for item, count in merged.items():
        while count > 0 and idx < len(slots):
            take = min(count, max_stack_for(item))
            slots[idx] = [item, take]
            idx += 1
            count -= take
    for b in inventory:
        inventory[b] = 0
    for r in resources:
        resources[r] = 0
    for i in range(HOTBAR_SLOTS):
        HOTBAR[i] = None
        hotbar_stacks[i] = None
    for i in range(len(inv_slots)):
        inv_slots[i] = None
    equipped_slots = [None for _ in range(EQUIPPED_SLOT_COUNT)]
    armor_slots = {k: None for k in ARMOR_SLOTS}
    offhand_slot = None
    craft_grid = []
    say(f"You died! Your items are sealed in a tombstone at ({gx}, {gy}). Press R to respawn.", 999)


def respawn_player():
    global health, hunger, game_over, player_sub_x, player_sub_y, player_vel_y, was_airborne
    if settings.get("hardcore", False):
        say("Hardcore worlds do not allow respawning. Load a backup or start a new world.", 4.0)
        return
    health = 100.0
    hunger = 100.0
    game_over = False
    if respawn_point and in_bounds(int(respawn_point[0]), int(respawn_point[1])):
        stx, sty = int(respawn_point[0]), int(respawn_point[1])
        player.topleft = (stx * TILE, (sty - 2) * TILE)
    else:
        stx = 12
        sty = max(2, surface_map[stx] - 3)
        player.topleft = (stx * TILE, sty * TILE)
    player_sub_x, player_sub_y = float(player.x), float(player.y)
    player_vel_y = 0.0
    was_airborne = False
    say("Respawned! Find your tombstone to recover your items.")


def do_jump():
    global player_vel_y, on_ground
    if player_on_ladder(player):
        return
    if on_ground:
        player_vel_y = -JUMP_SPEED
        on_ground = False
        play_sound("jump")


TOOL_PREFIX_TIER = {"wooden": 1, "stone": 2, "iron": 3, "golden": 4, "diamond": 5}


def _tool_tier_of(item_name: str | None) -> int:
    if not isinstance(item_name, str):
        return 0
    return TOOL_PREFIX_TIER.get(item_name.split("_", 1)[0], 0)


def get_best_pickaxe_tier():
    if resources.get("diamond_pickaxe", 0) > 0:
        return 5
    if resources.get("golden_pickaxe", 0) > 0:
        return 4
    if resources.get("iron_pickaxe", 0) > 0:
        return 3
    if resources.get("stone_pickaxe", 0) > 0:
        return 2
    if resources.get("wooden_pickaxe", 0) > 0 or has_pickaxe:
        return 1
    return 0


def get_held_tool_name(suffix: str) -> str | None:
    if 0 <= selected_slot < len(HOTBAR):
        h = HOTBAR[selected_slot]
        if isinstance(h, str) and h.endswith(suffix) and (creative_mode or resources.get(h, 0) > 0):
            return h
    gear_index = {"_sword": 0, "_pickaxe": 1, "_axe": 2, "_shovel": 3}.get(suffix)
    if gear_index is not None:
        equipped = get_equipped_gear(gear_index)
        if isinstance(equipped, str) and equipped.endswith(suffix) and (creative_mode or resources.get(equipped, 0) > 0):
            return equipped
    return None


def get_held_pickaxe_name():
    return get_held_tool_name("_pickaxe")


def get_active_pickaxe_tier() -> int:
    held = get_held_pickaxe_name()
    if held is not None:
        return _tool_tier_of(held)
    return get_best_pickaxe_tier()


def get_active_axe_tier() -> int:
    held = get_held_tool_name("_axe")
    return _tool_tier_of(held) if held is not None else 0


def get_active_shovel_tier() -> int:
    held = get_held_tool_name("_shovel")
    return _tool_tier_of(held) if held is not None else 0


def try_shoot_bow(aim_wx: float, aim_wy: float) -> bool:
    global bow_cooldown, arm_swing_timer, arm_swing_kind, facing
    if bow_cooldown > 0:
        return False
    held = HOTBAR[selected_slot] if 0 <= selected_slot < len(HOTBAR) else None
    if held != "bow":
        held = get_equipped_gear_by_kind("bow")
    if held != "bow" or resources.get("bow", 0) <= 0:
        return False
    if resources.get("arrow", 0) <= 0:
        say("Out of Arrows! Craft Arrows or defeat Skeletons.", 2.0)
        return False
    resources["arrow"] = max(0, resources.get("arrow", 0) - 1)
    damage_tool("bow", 1)
    dx = aim_wx - player.centerx
    dy = aim_wy - player.centery
    if abs(dx) > 2:
        facing = 1 if dx >= 0 else -1
    ang = math.atan2(dy, dx)
    speed = 640.0
    arrows.append({
        "x": float(player.centerx + math.cos(ang) * 14),
        "y": float(player.centery + math.sin(ang) * 14),
        "vx": math.cos(ang) * speed,
        "vy": math.sin(ang) * speed - 40.0,
        "life": 2.4,
        "dmg": 5.5,
        "from_player": True,
    })
    bow_cooldown = 0.42
    arm_swing_timer, arm_swing_kind = 0.25, "attack"
    play_sound("bow")
    return True


def use_hoe_on_tile(tx, ty):
    global arm_swing_timer, arm_swing_kind
    if not in_bounds(tx, ty) or not within_reach(tx, ty) or not has_mining_line_of_sight(tx, ty):
        return False
    current = block_at(tx, ty)
    above = block_at(tx, ty - 1)
    above_tree = tree_layer[ty - 1][tx] if in_bounds(tx, ty - 1) else AIR
    if current in (GRASS, DIRT, SNOW_BLOCK) and above in (AIR, TALL_GRASS, SNOW_LAYER) and above_tree in (AIR, TALL_GRASS, SNOW_LAYER):
        set_block(tx, ty, FARMLAND)
        if above != AIR:
            set_block(tx, ty - 1, AIR)
        if above_tree != AIR and in_bounds(tx, ty - 1):
            tree_layer[ty - 1][tx] = AIR
        damage_tool("wooden_hoe", 1)
        arm_swing_timer, arm_swing_kind = 0.34, "mine"
        play_sound("hit_earth")
        spawn_block_particles(tx, ty, FARMLAND)
        if random.random() < 0.35:
            collect_resource("wheat_seeds", 1)
            say("Tilled Farmland and found Wheat Seeds!")
        else:
            say("Tilled soil into Farmland.")
        return True
    if current == FARMLAND and above in (WHEAT_CROP, CARROT_CROP):
        grown = crop_growth.get((tx, ty - 1), 0.0) >= 8.0
        set_block(tx, ty - 1, AIR)
        crop_growth.pop((tx, ty - 1), None)
        damage_tool("wooden_hoe", 1)
        arm_swing_timer, arm_swing_kind = 0.24, "mine"
        play_sound("break_leaves")
        spawn_block_particles(tx, ty - 1, above)
        if above == WHEAT_CROP:
            collect_resource("wheat", 2 if grown else 1)
            collect_resource("wheat_seeds", 2 if grown else 1)
            say("Harvested Wheat!" if grown else "Harvested young Wheat.")
        else:
            collect_resource("carrot", 2 if grown else 1)
            say("Harvested Carrots!" if grown else "Harvested Carrot.")
        return True
    return False


def mine_block(tx, ty, dt):
    global mining_target, mining_progress, mining_duration
    global arm_swing_timer, arm_swing_kind, mining_swing_clock

    if not in_bounds(tx, ty) or not within_reach(tx, ty) or not has_mining_line_of_sight(tx, ty):
        mining_target, mining_progress = None, 0.0
        return

    layer_name = "world"
    block = block_at(tx, ty)
    if block == AIR:
        if tree_canopy_layer[ty][tx] != AIR:
            block = tree_canopy_layer[ty][tx]
            layer_name = "canopy"
        else:
            block = tree_layer[ty][tx]
            layer_name = "tree"
    if block == AIR and background_layer[ty][tx] != AIR:
        block = background_layer[ty][tx]
        layer_name = "background"
    if block == AIR or block == WATER:
        # Water is a fluid tile, not a mineable block. It never takes damage,
        # produces particles, or drops an inventory item.
        mining_target, mining_progress = None, 0.0
        return

    target = (tx, ty, layer_name)
    if mining_target != target:
        mining_target, mining_progress = target, 0.0
        mining_swing_clock = 0.0

    mining_swing_clock += dt
    if mining_swing_clock >= 0.22:
        mining_swing_clock = 0.0
        arm_swing_timer, arm_swing_kind = 0.24, "mine"
        play_sound(f"hit_{_block_material(block)}")

    tier = get_active_pickaxe_tier()
    axe_tier = get_active_axe_tier()
    shovel_tier = get_active_shovel_tier()
    held_pick = get_held_pickaxe_name()
    held_axe = get_held_tool_name("_axe")
    held_shovel = get_held_tool_name("_shovel")
    duration = 0.42
    stone_group = (STONE, COBBLESTONE, STONE_BRICK, SANDSTONE, COAL, IRON_ORE, GOLD_ORE, DIAMOND_ORE, FURNACE, STONE_WALL)
    wood_group = set(WOOD_BLOCKS) | set(PLANK_BLOCKS) | {CRAFTING_TABLE, CHEST, FENCE, DOOR_CLOSED, DOOR_OPEN, BED, WOOD_WALL, LADDER}
    earth_group = (GRASS, DIRT, FARMLAND, SAND, SNOW_BLOCK)
    if creative_mode:
        duration = 0.06
    elif block in stone_group:
        # Wood(1) -> Stone(2) -> Iron(3) -> Gold(4, ultra-fast) -> Diamond(5, fastest)
        duration = {5: 0.16, 4: 0.22, 3: 0.36, 2: 0.62, 1: 1.05, 0: 2.60}[tier]
    elif block in wood_group:
        duration = {5: 0.12, 4: 0.15, 3: 0.22, 2: 0.30, 1: 0.40, 0: 0.58}[axe_tier]
    elif block in earth_group:
        duration = {5: 0.08, 4: 0.10, 3: 0.15, 2: 0.20, 1: 0.28, 0: 0.42}[shovel_tier]
    elif block in LEAVES_BLOCKS or block in SAPLING_BLOCKS or block in (WHEAT_CROP, CARROT_CROP, TALL_GRASS, FLOWER, FERN, BUSH, MUSHROOM, BLUE_FLOWER, SHELF_MUSHROOM, BEE_NEST, FALLEN_LOG, CAVE_MOSS, GLOW_CRYSTAL, STALACTITE, STALAGMITE, SNOW_LAYER, CACTUS, SUGAR_CANE):
        duration = 0.18

    mining_duration = duration
    mining_progress += dt
    if mining_progress >= duration:
        drop = BLOCKS[block]["drop"]
        has_shovel = held_shovel is not None
        if block == COAL:
            drop = "coal" if (creative_mode or tier >= 1) else None
            if not creative_mode and tier < 1:
                say("Need a Pickaxe to mine Coal Ore!")
        elif block == IRON_ORE:
            drop = "raw_iron" if (creative_mode or tier >= 2) else None
            if not creative_mode and tier < 2:
                say("Need a Stone Pickaxe or better for Iron Ore!")
        elif block == GOLD_ORE:
            drop = "raw_gold" if (creative_mode or tier >= 3) else None
            if not creative_mode and tier < 3:
                say("Need an Iron Pickaxe or better for Gold Ore!")
        elif block == DIAMOND_ORE:
            drop = "diamond" if (creative_mode or tier >= 3) else None
            if not creative_mode and tier < 3:
                say("Need an Iron, Gold, or Diamond Pickaxe for Diamond Ore!")
        if block == SNOW_LAYER:
            drop = None
            collect_resource("snowball", 1)
        elif block == SNOW_BLOCK:
            drop = SNOW_BLOCK if has_shovel else None
            if not has_shovel:
                collect_resource("snowball", 4)

        paired_block_removed = None
        if block in (BED, DOOR_CLOSED, DOOR_OPEN):
            partner = None
            if block == BED:
                for px in (tx - 1, tx + 1):
                    if in_bounds(px, ty) and block_at(px, ty) == BED:
                        partner = (px, ty); break
            else:
                for py in (ty - 1, ty + 1):
                    if in_bounds(tx, py) and block_at(tx, py) in (DOOR_CLOSED, DOOR_OPEN):
                        partner = (tx, py); break
            if partner:
                set_block(partner[0], partner[1], AIR)
                paired_block_removed = partner
        if block in (CHEST, TOMBSTONE):
            for slot in chest_inventories.pop(f"{tx},{ty}", []):
                if slot is not None:
                    s_item, s_cnt = slot
                    if isinstance(s_item, int):
                        for _ in range(s_cnt):
                            collect_block(s_item)
                    else:
                        collect_resource(s_item, s_cnt)
        elif block == FURNACE:
            _sync_open_furnace_to_store()
            f_entry = furnace_inventories.pop(f"{tx},{ty}", None)
            if f_entry is not None:
                for fk in ("input", "fuel", "output"):
                    fsl = f_entry.get(fk)
                    if fsl is not None and fsl[1] > 0:
                        if isinstance(fsl[0], int):
                            for _ in range(fsl[1]):
                                collect_block(fsl[0])
                        else:
                            collect_resource(fsl[0], fsl[1])
            if furnace_state.get("pos") == (tx, ty):
                furnace_state["pos"] = None
                furnace_state["input"] = furnace_state["fuel"] = furnace_state["output"] = None
                furnace_state["progress"] = furnace_state["burn_left"] = furnace_state["burn_max"] = 0.0
        elif block == WHEAT_CROP:
            grown = crop_growth.get((tx, ty), 0.0) >= 8.0
            collect_resource("wheat", 2 if grown else 1)
            collect_resource("wheat_seeds", 2 if grown else 1)
        elif block == CARROT_CROP:
            grown = crop_growth.get((tx, ty), 0.0) >= 8.0
            collect_resource("carrot", 2 if grown else 1)
        elif block == TALL_GRASS:
            if random.random() < 0.35:
                collect_resource("wheat_seeds", 1)
            elif random.random() < 0.15:
                collect_resource("carrot", 1)

        if drop is not None:
            if isinstance(drop, int):
                collect_block(drop)
            else:
                collect_resource(drop, 1)
            say(f"Picked up 1 {item_label(drop)}.", 1.8)

        if held_pick and block in stone_group:
            damage_tool(held_pick, 1)
        if held_axe and block in wood_group:
            damage_tool(held_axe, 1)
        if held_shovel and block in earth_group:
            damage_tool(held_shovel, 1)

        play_sound(f"break_{_block_material(block)}")
        spawn_block_particles(tx, ty, block)
        if layer_name == "background":
            background_layer[ty][tx] = AIR
        elif layer_name == "canopy":
            tree_canopy_layer[ty][tx] = AIR
        elif layer_name == "tree":
            # Remember the trunk base before removing this log. Once its final
            # vertical log is gone, queue a slow natural regrowth at that soil.
            trunk_base_y = ty
            if block in WOOD_BLOCKS:
                # Find the soil directly beneath the original trunk column,
                # even if the lower logs were chopped before the upper ones.
                while (trunk_base_y + 1 < WORLD_H
                       and world[trunk_base_y + 1][tx] == AIR):
                    trunk_base_y += 1
            tree_layer[ty][tx] = AIR
            if block in WOOD_BLOCKS:
                trunk_remains = any(
                    tree_layer[yy][tx] in WOOD_BLOCKS
                    for yy in range(max(0, trunk_base_y - 8), trunk_base_y + 1)
                )
                if not trunk_remains and in_bounds(tx, trunk_base_y + 1):
                    sap_type = BIRCH_SAPLING if block == BIRCH_WOOD else (SPRUCE_SAPLING if block == SPRUCE_WOOD else SAPLING)
                    if world[trunk_base_y + 1][tx] in (GRASS, DIRT, FARMLAND, SNOW_BLOCK):
                        tree_regrowth[(tx, trunk_base_y)] = [180.0, sap_type]
            player_placed_cacti.discard((tx, ty))
            crop_growth.pop((tx, ty), None)
            if block == CACTUS:
                above_y = ty - 1
                while above_y >= 0 and tree_layer[above_y][tx] == CACTUS:
                    tree_layer[above_y][tx] = AIR
                    player_placed_cacti.discard((tx, above_y))
                    spawn_block_particles(tx, above_y, CACTUS)
                    collect_block(CACTUS)
                    above_y -= 1
            break_unsupported_plants_above(tx, ty)
        else:
            set_block(tx, ty, AIR)
            break_unsupported_plants_above(tx, ty)
        mark_map_dirty()
        mining_target, mining_progress = None, 0.0


def _get_sword_damage() -> float:
    held = HOTBAR[selected_slot] if 0 <= selected_slot < len(HOTBAR) else None
    if not (isinstance(held, str) and held.endswith("_sword")):
        held = get_equipped_gear_by_kind("sword")
    if isinstance(held, str) and (creative_mode or resources.get(held, 0) > 0):
        if "diamond_sword" in held:
            return 7.5
        if "golden_sword" in held:
            return 6.0
        if "iron_sword" in held:
            return 5.0
        if "stone_sword" in held:
            return 3.5
        if "wooden_sword" in held:
            return 2.5
    return 1.0


def _animal_drops(animal):
    kind = animal.get("kind")
    if kind == "chicken":
        return {"raw_chicken": random.randint(1, 2), "feather": random.randint(1, 3)}
    if kind == "cow":
        return {"raw_beef": 2, "leather": 1}
    if kind == "pig":
        return {"raw_pork": random.randint(1, 3)}
    if kind == "sheep":
        color = animal.get("wool_color", "white") or "white"
        wool_item = "wool" if color == "white" else f"wool_{color}"
        return {wool_item: 2}
    return {}


def hit_entity_at(wx, wy):
    global attack_cooldown, arm_swing_timer, arm_swing_kind
    if attack_cooldown > 0:
        return False

    dmg = _get_sword_damage()
    held = HOTBAR[selected_slot] if 0 <= selected_slot < len(HOTBAR) else None
    if not (isinstance(held, str) and held.endswith("_sword")):
        held = get_equipped_gear_by_kind("sword")
    used_sword = isinstance(held, str) and held.endswith("_sword") and resources.get(held, 0) > 0

    for animal in animals:
        if not animal["alive"]:
            continue
        rect = pygame.Rect(round(animal["x"]), round(animal["y"]), animal.get("w", 38), animal.get("h", 32))
        if rect.collidepoint(wx, wy) and math.hypot(player.centerx - rect.centerx, player.centery - rect.centery) <= REACH:
            animal["hp"] -= dmg
            if used_sword:
                damage_tool(held, 1)
            attack_cooldown = 0.36
            arm_swing_timer, arm_swing_kind = 0.28, "attack"
            animal["hit_flash"] = 0.18
            play_sound("hit_wood")
            play_sound("animal_hit")
            flee_dir = 1 if rect.centerx >= player.centerx else -1
            kb_x = max(0.0, min(float(WORLD_W * TILE - animal["w"]), animal["sub_x"] + flee_dir * 10.0))
            kb_rect = pygame.Rect(round(kb_x), round(animal["sub_y"]), animal.get("w", 38), animal.get("h", 32))
            if not colliding_tiles(kb_rect, include_fences=True):
                animal["sub_x"] = kb_x
            animal["flee_timer"], animal["flee_dir"], animal["roam_dir"] = 3.2, flee_dir, flee_dir
            if animal.get("on_ground", False):
                animal["vel_y"] = -310.0
                animal["on_ground"] = False
            a_name = animal.get("name", animal["kind"].title())
            if animal["hp"] <= 0:
                animal["alive"] = False
                play_sound("item_drop")
                drops = _animal_drops(animal)
                for k_item, amt in drops.items():
                    collect_resource(k_item, amt)
                say(f"{a_name} dropped: " + ", ".join(f"{amt} {k_item.replace('_', ' ')}" for k_item, amt in drops.items()))
            return True

    for mob in hostiles:
        if not mob["alive"]:
            continue
        rect = pygame.Rect(round(mob["x"]), round(mob["y"]), mob["w"], mob["h"])
        if rect.collidepoint(wx, wy) and math.hypot(player.centerx - rect.centerx, player.centery - rect.centery) <= REACH * 1.15:
            mob["hp"] -= dmg
            if used_sword:
                damage_tool(held, 1)
            attack_cooldown = 0.36
            arm_swing_timer, arm_swing_kind = 0.28, "attack"
            mob["hit_flash"] = 0.18
            knock_dir = 1 if rect.centerx >= player.centerx else -1
            mob["sub_x"] = max(0.0, min(float(WORLD_W * TILE - mob["w"]), mob["sub_x"] + knock_dir * 14.0))
            mob["vel_y"] = -300.0
            play_sound("hit_stone")
            if mob["hp"] <= 0:
                mob["alive"] = False
                play_sound("item_drop")
                if mob["kind"] == "slime":
                    collect_resource("slimeball", {0: 1, 1: 2, 2: 4}.get(int(mob.get("slime_size", 1)), 1))
                    split_slime_after_death(mob)
                if mob["kind"] == "zombie":
                    collect_resource("rotten_flesh", 1)
                    if random.random() < 0.35:
                        collect_resource("carrot", 1)
                    say("Defeated Zombie!")
                elif mob["kind"] == "spider":
                    collect_resource("string", random.randint(1, 3))
                elif mob["kind"] == "skeleton":
                    collect_resource("bone", 1)
                    collect_resource("arrow", random.randint(1, 3))
                    say("Defeated Skeleton! (+Bone & Arrows)")
                else:
                    if random.random() < 0.5:
                        collect_resource("apple", 1)
                    say("Defeated Slime!")
            return True
    return False


def place_block(tx, ty):
    if not in_bounds(tx, ty) or not within_reach(tx, ty):
        return
    held = HOTBAR[selected_slot]
    if held is None:
        say("Select an item in your hotbar or press E for inventory.")
        return
    if held in ("wheat_seeds", "carrot"):
        if not creative_mode and resources.get(held, 0) <= 0:
            say(f"No {item_label(held)} left.")
            return
        plant_pos = None
        if block_at(tx, ty) == FARMLAND and in_bounds(tx, ty - 1) and block_at(tx, ty - 1) == AIR:
            plant_pos = (tx, ty - 1)
        elif block_at(tx, ty) == AIR and in_bounds(tx, ty + 1) and block_at(tx, ty + 1) == FARMLAND:
            plant_pos = (tx, ty)
        if plant_pos is not None:
            px_c, py_c = plant_pos
            crop_b = WHEAT_CROP if held == "wheat_seeds" else CARROT_CROP
            set_block(px_c, py_c, crop_b)
            crop_growth[(px_c, py_c)] = 0.0
            if not creative_mode:
                resources[held] = max(0, resources.get(held, 0) - 1)
                if resources[held] <= 0 and HOTBAR[selected_slot] == held:
                    HOTBAR[selected_slot] = None
            mark_map_dirty()
            play_sound("place")
            say(f"Planted {item_label(crop_b)}!")
            return
        say("Plant seeds only on tilled Farmland (use a Hoe on Grass/Dirt first).")
        return

    if held == "wooden_hoe":
        use_hoe_on_tile(tx, ty)
        return

    if held in (WHEAT_CROP, CARROT_CROP):
        crop_pos = None
        if block_at(tx, ty) == FARMLAND and in_bounds(tx, ty - 1) and block_at(tx, ty - 1) == AIR:
            crop_pos = (tx, ty - 1)
        elif block_at(tx, ty) == AIR and in_bounds(tx, ty + 1) and block_at(tx, ty + 1) == FARMLAND:
            crop_pos = (tx, ty)
        if crop_pos is None:
            say("Crops need to be planted on Farmland.")
            return
        set_block(crop_pos[0], crop_pos[1], held)
        crop_growth[crop_pos] = 0.0
        if not creative_mode:
            inventory[held] = max(0, inventory.get(held, 0) - 1)
        play_sound("place")
        return

    if held == SUGAR_CANE:
        if not creative_mode and inventory.get(SUGAR_CANE, 0) <= 0:
            say("No Sugar Cane left.")
            return
        place_y = ty
        if block_at(tx, ty) != AIR and in_bounds(tx, ty - 1) and block_at(tx, ty - 1) == AIR:
            place_y = ty - 1
        if not in_bounds(tx, place_y) or block_at(tx, place_y) != AIR or tree_layer[place_y][tx] != AIR:
            return
        if not _plant_supported_at(tx, place_y, SUGAR_CANE):
            say("Sugar cane needs grass, dirt or sand beside water.")
            return
        stack_height = 1
        scan_y = place_y - 1
        while in_bounds(tx, scan_y) and (block_at(tx, scan_y) == SUGAR_CANE or tree_layer[scan_y][tx] == SUGAR_CANE):
            stack_height += 1
            scan_y -= 1
        scan_y = place_y + 1
        while in_bounds(tx, scan_y) and (block_at(tx, scan_y) == SUGAR_CANE or tree_layer[scan_y][tx] == SUGAR_CANE):
            stack_height += 1
            scan_y += 1
        if stack_height > 3:
            say("Sugar cane can only grow three blocks tall.")
            return
        set_block(tx, place_y, SUGAR_CANE)
        crop_growth[(tx, place_y)] = 0.0
        if not creative_mode:
            inventory[SUGAR_CANE] = max(0, inventory.get(SUGAR_CANE, 0) - 1)
        play_sound("place")
        return

    if not isinstance(held, int) or held not in PLACEABLE:
        return
    if inventory.get(held, 0) <= 0 and not creative_mode:
        say(f"No {BLOCKS[held]['name']} left.")
        return

    if held in SAPLING_BLOCKS:
        if block_at(tx, ty) != AIR or tree_layer[ty][tx] != AIR or tree_canopy_layer[ty][tx] != AIR:
            return
        if block_at(tx, ty + 1) not in (GRASS, DIRT, FARMLAND, SNOW_BLOCK):
            say("Saplings need soil below them.")
            return
        tree_layer[ty][tx] = held
        crop_growth[(tx, ty)] = 0.0
        inventory[held] = max(0, inventory.get(held, 0) - (0 if creative_mode else 1))
        play_sound("place")
        say(f"Planted {BLOCKS[held]['name']}!")
        return

    if held == CACTUS:
        if block_at(tx, ty) != AIR or tree_layer[ty][tx] != AIR or tree_canopy_layer[ty][tx] != AIR:
            return
        below_b = block_at(tx, ty + 1)
        below_t = (tree_canopy_layer[ty + 1][tx] if in_bounds(tx, ty + 1) and tree_canopy_layer[ty + 1][tx] != AIR
               else (tree_layer[ty + 1][tx] if in_bounds(tx, ty + 1) else AIR))
        if below_b != SAND and below_t != CACTUS:
            say("Cacti need Sand or another Cactus below them.")
            return
        tree_layer[ty][tx] = CACTUS
        player_placed_cacti.add((tx, ty))
        inventory[CACTUS] -= 1
        play_sound("place")
        say("Planted Cactus in background (watch out for prickles!).")
        return

    if held == TOMBSTONE and creative_mode:
        if block_at(tx, ty) != AIR or pygame.Rect(tx * TILE, ty * TILE, TILE, TILE).colliderect(player):
            return
        set_block(tx, ty, TOMBSTONE)
        get_chest_slots(tx, ty)
        mark_map_dirty()
        say("Placed an empty tombstone container.")
        return

    if held in (DOOR_CLOSED, DOOR_OPEN):
        top_y = ty - 1
        if not in_bounds(tx, top_y) or block_at(tx, ty) not in (AIR, TALL_GRASS, SNOW_LAYER) or block_at(tx, top_y) not in (AIR, TALL_GRASS, SNOW_LAYER):
            say("A door needs two clear vertical spaces.")
            return
        if not solid_at(tx, ty + 1):
            say("Doors need a solid floor beneath them.")
            return
        door_rect = pygame.Rect(tx * TILE, top_y * TILE, TILE, TILE * 2)
        if door_rect.colliderect(player):
            say("Move out of the way before placing the door.")
            return
        set_block(tx, top_y, DOOR_CLOSED)
        set_block(tx, ty, DOOR_CLOSED)
        inventory[DOOR_CLOSED] = max(0, inventory.get(DOOR_CLOSED, 0) - (0 if creative_mode else 1))
        mark_map_dirty()
        play_sound("place")
        say("Placed a two-block door.")
        return

    if held == BED:
        # Beds occupy two horizontal tiles and require clear space above a floor.
        if not in_bounds(tx + 1, ty) or block_at(tx, ty) not in (AIR, TALL_GRASS, SNOW_LAYER) or block_at(tx + 1, ty) not in (AIR, TALL_GRASS, SNOW_LAYER):
            say("A bed needs two clear horizontal spaces.")
            return
        if not solid_at(tx, ty + 1) or not solid_at(tx + 1, ty + 1):
            say("Beds need a solid floor beneath both halves.")
            return
        bed_rect = pygame.Rect(tx * TILE, ty * TILE, TILE * 2, TILE)
        if bed_rect.colliderect(player):
            say("Move out of the way before placing the bed.")
            return
        set_block(tx, ty, BED)
        set_block(tx + 1, ty, BED)
        inventory[BED] = max(0, inventory.get(BED, 0) - (0 if creative_mode else 1))
        mark_map_dirty()
        play_sound("place")
        say("Placed a two-block bed. Right-click it to sleep and set your respawn point.")
        return

    if held in TREE_LAYER_PLACEABLE:
        if held in WALL_BLOCKS:
            if tree_layer[ty][tx] != AIR:
                return
            supported_wall = (
                background_layer[ty][tx] != AIR
                or any(
                    in_bounds(nx, ny) and (solid_at(nx, ny) or tree_layer[ny][nx] in WALL_BLOCKS)
                    for nx, ny in ((tx - 1, ty), (tx + 1, ty), (tx, ty - 1), (tx, ty + 1))
                )
            )
            if not supported_wall:
                say("Place walls adjacent to a solid block or another wall.")
                return
            tree_layer[ty][tx] = held
            inventory[held] = max(0, inventory.get(held, 0) - (0 if creative_mode else 1))
            mark_map_dirty()
            play_sound("place")
            return

        if block_at(tx, ty) not in (AIR, TALL_GRASS, SNOW_LAYER):
            return
        if tree_layer[ty][tx] not in (AIR, TALL_GRASS, SNOW_LAYER):
            return
        if tree_canopy_layer[ty][tx] != AIR:
            return
        if held in LIGHT_ITEMS:
            supported_light = any(
                in_bounds(nx, ny) and (
                    solid_at(nx, ny) or tree_layer[ny][nx] in (WOOD_BLOCKS | WALL_BLOCKS)
                    or background_layer[ny][nx] != AIR
                )
                for nx, ny in ((tx-1,ty),(tx+1,ty),(tx,ty-1),(tx,ty+1))
            )
            if not supported_light:
                say("Torches and lanterns need a nearby block or background wall to attach to.")
                return
        elif held == LADDER:
            supported_ladder = (
                background_layer[ty][tx] != AIR
                or any(
                    in_bounds(nx, ny) and (
                        solid_at(nx, ny)
                        or tree_layer[ny][nx] == LADDER
                        or tree_layer[ny][nx] in WALL_BLOCKS
                        or tree_layer[ny][nx] in WOOD_BLOCKS
                    )
                    for nx, ny in ((tx - 1, ty), (tx + 1, ty), (tx, ty - 1), (tx, ty + 1))
                )
            )
            if not supported_ladder:
                say("Ladders need a solid surface, wall, or adjacent ladder.")
                return
        elif held in (FENCE, CHEST, CRAFTING_TABLE, FURNACE):
            supported_util = any(
                in_bounds(nx, ny) and (solid_at(nx, ny) or tree_layer[ny][nx] in (FENCE, CHEST, CRAFTING_TABLE, FURNACE))
                for nx, ny in ((tx - 1, ty), (tx + 1, ty), (tx, ty - 1), (tx, ty + 1))
            )
            if not supported_util:
                say("Place next to a floor or solid block.")
                return
        tree_layer[ty][tx] = held
        if held == CHEST:
            get_chest_slots(tx, ty)
        elif held == FURNACE:
            get_furnace_entry(tx, ty)
        inventory[held] = max(0, inventory.get(held, 0) - (0 if creative_mode else 1))
        mark_map_dirty()
        play_sound("place")
        return

    if block_at(tx, ty) not in (AIR, TALL_GRASS, SNOW_LAYER):
        return

    supported = any(
        in_bounds(nx, ny) and (solid_at(nx, ny) or tree_layer[ny][nx] in WALL_BLOCKS)
        for nx, ny in ((tx - 1, ty), (tx + 1, ty), (tx, ty - 1), (tx, ty + 1))
    )
    if not supported:
        say("Place blocks next to a solid block.")
        return

    tile_rect = pygame.Rect(tx * TILE, ty * TILE, TILE, TILE)
    if BLOCKS[held]["solid"] and tile_rect.colliderect(player):
        say("Can't place a solid block inside yourself.")
        return

    set_block(tx, ty, held)
    inventory[held] = max(0, inventory.get(held, 0) - (0 if creative_mode else 1))
    mark_map_dirty()
    play_sound("place")


def _door_pair_top(tx, ty):
    """Return the top tile of a paired two-tile door, or the tile itself for a single tile."""
    if in_bounds(tx, ty - 1) and block_at(tx, ty - 1) in (DOOR_CLOSED, DOOR_OPEN):
        return ty - 1
    return ty

def _set_door_pair(tx, ty, state):
    top = _door_pair_top(tx, ty)
    set_block(tx, top, state)
    if in_bounds(tx, top + 1) and block_at(tx, top + 1) in (DOOR_CLOSED, DOOR_OPEN):
        set_block(tx, top + 1, state)
    mark_map_dirty()

def update_automatic_doors():
    """Open a paired door as the player approaches and close it after they leave."""
    min_x = max(0, int(camera_x // TILE) - 3)
    max_x = min(WORLD_W - 1, int((camera_x + SCREEN_W) // TILE) + 3)
    min_y = max(0, int(camera_y // TILE) - 3)
    max_y = min(WORLD_H - 1, int((camera_y + SCREEN_H) // TILE) + 3)
    seen = set()
    for ty in range(min_y, max_y + 1):
        for tx in range(min_x, max_x + 1):
            b = block_at(tx, ty)
            if b not in (DOOR_CLOSED, DOOR_OPEN):
                continue
            top = _door_pair_top(tx, ty)
            key = (tx, top)
            if key in seen:
                continue
            seen.add(key)
            paired = in_bounds(tx, top + 1) and block_at(tx, top + 1) in (DOOR_CLOSED, DOOR_OPEN)
            height = TILE * (2 if paired else 1)
            door_rect = pygame.Rect(tx * TILE, top * TILE, TILE, height)
            near = player.inflate(int(TILE * 1.1), int(TILE * 0.7)).colliderect(door_rect)
            current = block_at(tx, top)
            if near and current == DOOR_CLOSED:
                _set_door_pair(tx, top, DOOR_OPEN)
            elif not near and current == DOOR_OPEN and not player.colliderect(door_rect):
                _set_door_pair(tx, top, DOOR_CLOSED)

def _use_bucket(tx: int, ty: int) -> bool:
    """Fill an empty bucket from a source or place a source with a water bucket."""
    held = HOTBAR[selected_slot]
    if held not in ("empty_bucket", "water_bucket"):
        return False
    if not in_bounds(tx, ty) or not within_reach(tx, ty):
        return True
    if held == "empty_bucket":
        if block_at(tx, ty) == WATER and (_water_is_ocean(tx) or (tx, ty) in _WATER_SOURCE_TILES or (tx, ty) not in _WATER_FLOW_LEVELS):
            set_block(tx, ty, AIR)
            _WATER_SOURCE_TILES.discard((tx, ty))
            _WATER_FLOW_LEVELS.pop((tx, ty), None)
            if creative_mode:
                HOTBAR[selected_slot] = "water_bucket"
            else:
                resources["empty_bucket"] = max(0, resources.get("empty_bucket", 0) - 1)
                resources["water_bucket"] = resources.get("water_bucket", 0) + 1
                HOTBAR[selected_slot] = "water_bucket"
            mark_map_dirty()
            play_sound("item_drop")
            say("Water bucket filled.")
        else:
            say("Use an empty bucket on a still water source.")
        return True

    # Aim at the selected tile; if it is solid, place on its upper face.
    place_x, place_y = tx, ty
    if block_at(place_x, place_y) != AIR:
        if in_bounds(tx, ty - 1) and block_at(tx, ty - 1) == AIR:
            place_y = ty - 1
        else:
            say("There is no room to place water here.")
            return True
    if tree_layer[place_y][place_x] != AIR or block_at(place_x, place_y) != AIR:
        say("There is no room to place water here.")
        return True
    if not in_bounds(place_x, place_y + 1) or not solid_at(place_x, place_y + 1):
        say("Water needs a solid supporting block beneath it.")
        return True
    set_block(place_x, place_y, WATER)
    _WATER_SOURCE_TILES.add((place_x, place_y))
    _WATER_FLOW_LEVELS[(place_x, place_y)] = 0
    if creative_mode:
        HOTBAR[selected_slot] = "water_bucket"
    else:
        resources["water_bucket"] = max(0, resources.get("water_bucket", 0) - 1)
        resources["empty_bucket"] = resources.get("empty_bucket", 0) + 1
        if resources["water_bucket"] <= 0:
            HOTBAR[selected_slot] = "empty_bucket"
    mark_map_dirty()
    play_sound("place")
    say("Water source placed.")
    return True


def _validate_player_housing(door_x, door_y):
    """Terraria-inspired room check for player-built two-tile doors.

    Requires a modest enclosed footprint, background walls, a light source,
    a comfort item and a flat floor. Returns (valid, reason, bounds).
    """
    left, right = door_x - 4, door_x + 4
    top, bottom = door_y - 5, door_y + 1
    if left < 1 or right >= WORLD_W - 1 or top < 1 or bottom >= WORLD_H - 1:
        return False, "The room needs more enclosed space.", None
    area = (right-left+1) * (bottom-top+1)
    if area < 35 or area > 120:
        return False, "Rooms must be a sensible size (35–120 tiles).", None
    wall_count = 0
    for yy in range(top, bottom + 1):
        for xx in range(left, right + 1):
            if tree_layer[yy][xx] in WALL_BLOCKS or background_layer[yy][xx] in WALL_BLOCKS:
                wall_count += 1
    if wall_count < int(area * 0.72):
        return False, "Add background walls to most of the room.", None
    # A continuous floor and a closed upper/side shell are required.
    if not all(solid_at(xx, bottom + 1) for xx in range(left, right + 1)):
        return False, "The room needs a complete floor.", None
    if not all(solid_at(xx, top - 1) or tree_layer[top - 1][xx] in WALL_BLOCKS for xx in range(left, right + 1)):
        return False, "Finish enclosing the roof or ceiling.", None
    lights = any((world[yy][xx] in LIGHT_ITEMS or tree_layer[yy][xx] in LIGHT_ITEMS)
                 for yy in range(top, bottom + 1) for xx in range(left, right + 1))
    if not lights:
        return False, "Add a torch or lantern inside.", None
    comfort = any((world[yy][xx] in (BED, CHEST, CRAFTING_TABLE) or
                   tree_layer[yy][xx] in (BED, CHEST, CRAFTING_TABLE))
                  for yy in range(top, bottom + 1) for xx in range(left, right + 1))
    if not comfort:
        return False, "Add a bed, table or chest to make it feel lived in.", None
    # Entrance is the only deliberate break in the wall perimeter.
    side_openings = 0
    for yy in range(top, bottom + 1):
        if yy not in (door_y - 1, door_y) and (
            (world[yy][left] == AIR and tree_layer[yy][left] not in WALL_BLOCKS) or
            (world[yy][right] == AIR and tree_layer[yy][right] not in WALL_BLOCKS)
        ):
            side_openings += 1
    if side_openings:
        return False, "Close gaps in the side walls; keep one proper doorway.", None
    return True, "This room is suitable housing!", (left, top, right, bottom)


def _enter_player_built_home(tx, ty):
    valid, reason, bounds = _validate_player_housing(tx, ty)
    if not valid:
        say("Housing check: " + reason, 3.0)
        return False
    key = f"player_room:{tx}:{ty}"
    facade = next((f for f in generated_facades if f.get("id") == key), None)
    if facade is None:
        facade = {"id": key, "title": "Your Home", "style": "wood", "loot": [],
                  "door_x": tx, "door_y": ty, "level": 0, "repaired": True,
                  "remodel": 0, "block_house": True, "built_by_player": True,
                  "block_tiles": [], "wall_tiles": []}
        generated_facades.append(facade)
    enter_structure_interior(facade)
    say("Housing approved! Your room is ready to become a home.", 2.5)
    return True


def handle_right_click(tx, ty):
    global respawn_point, world_time, health, hunger
    if _use_bucket(tx, ty):
        return
    if in_bounds(tx, ty) and within_reach(tx, ty):
        b = block_at(tx, ty)
        t_b = tree_layer[ty][tx]
        if t_b in (DOOR_CLOSED, DOOR_OPEN):
            facade = next((f for f in generated_facades
                           if f.get("door_x") == tx and f.get("door_y") == ty), None)
            if facade is not None:
                enter_structure_interior(facade)
                return
        if b in (CHEST, TOMBSTONE) or t_b == CHEST:
            open_chest(tx, ty)
            return
        if b == BED:
            bed_left = tx - 1 if in_bounds(tx - 1, ty) and block_at(tx - 1, ty) == BED else tx
            respawn_point = [bed_left, ty]
            if is_daytime_now():
                say("Your respawn point is now set at this bed. You can only sleep at night.")
            else:
                world_time = 0.25
                health = min(100.0, health + 15.0)
                hunger = min(100.0, hunger + 10.0)
                say("You slept through the night. Morning has arrived; your respawn point is set here.")
            return
        if b == FURNACE or t_b == FURNACE:
            open_furnace(tx, ty)
            return
        if b == CRAFTING_TABLE or t_b == CRAFTING_TABLE:
            open_inventory_ui(from_crafting_table=True)
            return
        if b in (DOOR_CLOSED, DOOR_OPEN):
            top_door = ty - 1 if in_bounds(tx, ty - 1) and block_at(tx, ty - 1) in (DOOR_CLOSED, DOOR_OPEN) else ty
            generated = next((f for f in generated_facades if f.get("door_x") == tx and f.get("door_y") == top_door), None)
            if generated is not None:
                enter_structure_interior(generated)
                return
            if b == DOOR_CLOSED:
                _enter_player_built_home(tx, top_door)
                return
            new_state = DOOR_OPEN if b == DOOR_CLOSED else DOOR_CLOSED
            _set_door_pair(tx, ty, new_state)
            play_sound("place")
            return
        if b in (WHEAT_CROP, CARROT_CROP) and crop_growth.get((tx, ty), 0.0) >= 8.0:
            set_block(tx, ty, AIR)
            crop_growth.pop((tx, ty), None)
            spawn_block_particles(tx, ty, b)
            play_sound("break_leaves")
            if b == WHEAT_CROP:
                collect_resource("wheat", 2)
                collect_resource("wheat_seeds", 2)
                say("Harvested mature Wheat!")
            else:
                collect_resource("carrot", 2)
                say("Harvested mature Carrots!")
            mark_map_dirty()
            return
    place_block(tx, ty)


def craft_pickaxe_shortcut():
    if not near_block_type(CRAFTING_TABLE):
        say("Place a Crafting Table and open E to craft on the 3x3 grid!")
        return
    if resources.get("wooden_pickaxe", 0) > 0:
        say("You already have a Wooden Pickaxe.")
        return
    if resources.get("stick", 0) < 2:
        say("Need 3 Planks + 2 Sticks for a Wooden Pickaxe.")
        return
    for p_b in PLANK_BLOCKS:
        if inventory.get(p_b, 0) >= 3:
            inventory[p_b] -= 3
            resources["stick"] -= 2
            collect_resource("wooden_pickaxe", 1)
            play_sound("craft")
            say(f"Crafted a Wooden Pickaxe using {BLOCKS[p_b]['name']}!")
            return
    say("Need 3 Planks + 2 Sticks for a Wooden Pickaxe.")


def eat_selected_food(silent_if_full=False):
    global hunger, health, arm_swing_timer, arm_swing_kind
    item = HOTBAR[selected_slot]
    if item not in FOOD_ITEMS or resources.get(item, 0) <= 0:
        return False
    if hunger >= 100:
        if not silent_if_full:
            say("You're full right now.")
        return False
    resources[item] -= 1
    if item == "cooked_beef":
        hunger = min(100.0, hunger + 38.0)
        health = min(100.0, health + 14.0)
    elif item == "bread":
        hunger = min(100.0, hunger + 26.0)
        health = min(100.0, health + 6.0)
    elif item in ("apple", "carrot"):
        hunger = min(100.0, hunger + 18.0)
        health = min(100.0, health + 4.0)
    elif item == "rotten_flesh":
        hunger = min(100.0, hunger + 12.0)
        health = max(1.0, health - 8.0)
    else:
        hunger = min(100.0, hunger + 16.0)
    arm_swing_timer, arm_swing_kind = 0.28, "eat"
    play_sound("eat")
    say(f"Ate {item_label(item)}.")
    return True


def set_creative_hotbar_page(page):
    global creative_catalog_page
    catalogue = [b for b in BLOCKS if b != AIR] + list(RESOURCE_ITEMS)
    pages = max(1, math.ceil(len(catalogue) / HOTBAR_SLOTS))
    creative_catalog_page = int(page) % pages
    chunk = catalogue[creative_catalog_page * HOTBAR_SLOTS:(creative_catalog_page + 1) * HOTBAR_SLOTS]
    for i in range(HOTBAR_SLOTS):
        HOTBAR[i] = chunk[i] if i < len(chunk) else None
    rebuild_ui_slots_from_dicts()
    say(f"Creative hotbar {creative_catalog_page + 1}/{pages} (Press E for full Creative Catalogue).", 1.8)


def toggle_creative_mode():
    global creative_mode
    creative_mode = not creative_mode
    if creative_mode:
        set_creative_hotbar_page(0)
        say("Creative mode enabled: press E for the full Creative Catalogue; F3 returns to Survival.", 4.0)
    else:
        say("Creative mode disabled. Your current inventory has been kept.", 3.0)
    rebuild_ui_slots_from_dicts()


def create_new_world():
    global world, surface_map, tree_layer, biome_map, player_sub_x, player_sub_y
    global player_vel_x, player_vel_y, on_ground, facing
    global inventory, resources, HOTBAR, selected_slot, has_pickaxe, inventory_open, inv_active_tab
    global open_chest_pos, furnace_open, chest_inventories, armor_slots, offhand_slot, equipped_slots
    global drag_stack, drag_source, drag_visited_slots, craft_auto_divided_slots
    global craft_grid, craft_output, particles, animals, hostiles, arrows, crop_growth
    global fall_start_y, was_airborne, health, hunger, xp_progress, world_time, tree_regrowth
    global mining_target, mining_progress, last_hunger_tick, starvation_timer, starvation_damage_tick, game_over, in_start_menu
    global pause_menu_open, auto_save_timer, held_popup_text, held_popup_timer, _SPAWN_TIMER
    global tool_durability, weather_state, player_placed_cacti, respawn_point, creative_mode, tombstone_page, start_menu_mode
    global inv_slots, hotbar_stacks, armor_slots, offhand_slot
    global discovered_sites, journal_open, _journal_scan_timer
    global generated_facades, structure_loot_claimed, interior_state, journal_text, journal_cursor, journal_scroll

    world, surface_map, tree_layer, biome_map = make_world()
    discovered_sites = set()
    structure_loot_claimed = set()
    interior_state = None
    journal_text = ""
    journal_cursor = 0
    journal_scroll = 0
    journal_open = False
    _journal_scan_timer = 0.0
    spawn_ocean_fish_entities()
    player.size = (PLAYER_W, PLAYER_H)
    player.topleft = (24 * TILE, (surface_map[24] - 3) * TILE)
    player_sub_x, player_sub_y = float(player.x), float(player.y)
    player_vel_x = player_vel_y = 0.0
    on_ground = False
    facing = 1

    inventory = {block: 0 for block in BLOCKS}
    resources = {k: 0 for k in RESOURCE_ITEMS}
    tool_durability = {}
    player_placed_cacti = set()
    for i in range(HOTBAR_SLOTS):
        HOTBAR[i] = None
    selected_slot = 0
    held_popup_text = ""
    held_popup_timer = 0.0
    has_pickaxe = False
    inventory_open = False
    furnace_open = False
    inv_active_tab = "main"
    pause_menu_open = False
    auto_save_timer = 0.0
    _SPAWN_TIMER = 2.0
    open_chest_pos = None
    chest_inventories = {}
    # New-world structures seed their own loot after the ordinary inventory reset.
    for cx, cy, loot in generated_structure_chests:
        slots = [None for _ in range(CHEST_SLOTS)]
        for idx, stack in enumerate(loot[:CHEST_SLOTS]):
            if stack:
                slots[idx] = [stack[0], int(stack[1])]
        chest_inventories[f"{cx},{cy}"] = slots
    furnace_inventories.clear()
    furnace_state["pos"] = None
    furnace_state["input"] = furnace_state["fuel"] = furnace_state["output"] = None
    furnace_state["progress"] = furnace_state["burn_left"] = furnace_state["burn_max"] = 0.0
    armor_slots = {k: None for k in ARMOR_SLOTS}
    offhand_slot = None
    equipped_slots = [None for _ in range(EQUIPPED_SLOT_COUNT)]
    inv_slots = [None for _ in range(INV_SLOT_COUNT)]
    hotbar_stacks = [None for _ in range(HOTBAR_SLOTS)]
    drag_stack = drag_source = None
    drag_visited_slots = []
    craft_auto_divided_slots = set()
    craft_grid = []
    craft_output = None
    particles = []
    hostiles = []
    arrows = []
    dropped_items.clear()
    crop_growth = {}
    tree_regrowth = {}
    weather_state = "clear"
    respawn_point = None
    creative_mode = (start_menu_mode == "Creative")
    tombstone_page = 0

    animals = [
        make_animal("cow", 24, surface_map[24], []),
        make_animal("sheep", 52, surface_map[52], []),
        make_animal("sheep", 160, surface_map[160], []),
    ]
    fall_start_y = player.bottom
    was_airborne = False
    health = 100.0
    hunger = 100.0
    xp_progress = 0.0
    world_time = 0.25
    mining_target = None
    mining_progress = 0.0
    last_hunger_tick = 0.0
    starvation_timer = 0.0
    starvation_damage_tick = 0.0
    game_over = False
    in_start_menu = False
    for row in explored_tiles:
        for idx in range(len(row)):
            row[idx] = False
    mark_map_dirty()
    update_exploration_visibility(force=True)
    say("Created an open world! Press X to equip a Torch/Lantern in offhand.")


def save_game(auto=False):
    global auto_save_timer
    if inventory_open:
        sync_dicts_from_ui_slots()
    serialized_chests = {
        k: [[item_key_to_str(s[0]), int(s[1])] if s is not None else None for s in slots]
        for k, slots in chest_inventories.items()
    }
    serialized_equipped = [
        [item_key_to_str(s[0]), int(s[1])] if s is not None else None
        for s in equipped_slots
    ]
    _sync_open_furnace_to_store()
    serialized_furnaces = {}
    for fkey, fentry in furnace_inventories.items():
        serialized_furnaces[fkey] = {
            "pos": list(fentry["pos"]) if fentry.get("pos") is not None else None,
            "input": [item_key_to_str(fentry["input"][0]), int(fentry["input"][1])] if fentry.get("input") else None,
            "fuel": [item_key_to_str(fentry["fuel"][0]), int(fentry["fuel"][1])] if fentry.get("fuel") else None,
            "output": [item_key_to_str(fentry["output"][0]), int(fentry["output"][1])] if fentry.get("output") else None,
            "progress": float(fentry.get("progress", 0.0)),
            "burn_left": float(fentry.get("burn_left", 0.0)),
            "burn_max": float(fentry.get("burn_max", 0.0)),
        }
    data = {
        "schemaVersion": 3,
        "gameVersion": VERSION,
        "worldName": "Everdeep World",
        "world": world,
        "surface_map": surface_map,
        "tree_layer": tree_layer,
        "tree_canopy_layer": tree_canopy_layer,
        "background_layer": background_layer,
        "background_layer_version": 1,
        "biome_map": biome_map,
        "player": [player_sub_x, player_sub_y],
        "inventory": {str(k): v for k, v in inventory.items()},
        "health": health,
        "hunger": hunger,
        "starvation_timer": starvation_timer,
        "starvation_damage_tick": starvation_damage_tick,
        "world_time": world_time,
        "creative_mode": creative_mode,
        "respawn_point": respawn_point,
        "dropped_items": [{k: v for k, v in d.items()} for d in dropped_items],
        "has_pickaxe": has_pickaxe,
        "resources": resources,
        "tool_durability": tool_durability,
        "hotbar": HOTBAR,
        "chests": serialized_chests,
        "equipped_slots": serialized_equipped,
        "armor_slots": {
            key: ([item_key_to_str(slot[0]), int(slot[1])] if slot is not None else None)
            for key, slot in armor_slots.items()
        },
        "offhand_slot": (
            [item_key_to_str(offhand_slot[0]), int(offhand_slot[1])]
            if offhand_slot is not None else None
        ),
        "settings": dict(settings),
        "placed_cacti": [list(p) for p in player_placed_cacti],
        "explored_tiles": [[1 if cell else 0 for cell in row] for row in explored_tiles],
        "crop_growth": [[int(x), int(y), float(t)] for (x, y), t in crop_growth.items()],
        "tree_regrowth": [[int(x), int(y), float(v[0]), int(v[1])] for (x, y), v in tree_regrowth.items()],
        "furnace": {
            "pos": list(furnace_state["pos"]) if furnace_state.get("pos") is not None else None,
            "input": [item_key_to_str(furnace_state["input"][0]), int(furnace_state["input"][1])] if furnace_state.get("input") else None,
            "fuel": [item_key_to_str(furnace_state["fuel"][0]), int(furnace_state["fuel"][1])] if furnace_state.get("fuel") else None,
            "output": [item_key_to_str(furnace_state["output"][0]), int(furnace_state["output"][1])] if furnace_state.get("output") else None,
            "progress": float(furnace_state.get("progress", 0.0)),
            "burn_left": float(furnace_state.get("burn_left", 0.0)),
            "burn_max": float(furnace_state.get("burn_max", 0.0)),
        },
        "furnaces": serialized_furnaces,
        "discovery_sites": generated_discovery_sites,
        "discovered_sites": sorted(discovered_sites),
        "journal_text": str(journal_text)[:12000],
        "structure_facades": generated_facades,
        "structure_loot_claimed": sorted(structure_loot_claimed),
    }
    try:
        temp_save = SAVE_FILE.with_suffix(SAVE_FILE.suffix + ".tmp")
        temp_save.write_text(json.dumps(data, allow_nan=False), encoding="utf-8")
        temp_save.replace(SAVE_FILE)
        auto_save_timer = 0.0
        say("Auto-saved world." if auto else "World saved.")
    except (OSError, TypeError, ValueError) as exc:
        say(f"Save failed: {exc}")


def export_save_file():
    """Export the current JSON world save to a user-selected location."""
    save_game(auto=True)
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk(); root.withdraw(); root.attributes("-topmost", True)
        path = filedialog.asksaveasfilename(title="Export Everdeep Save", defaultextension=".json",
            filetypes=[("Everdeep Save", "*.json"), ("All files", "*.*")], initialfile="everdeep_world.json")
        root.destroy()
        if path:
            Path(path).write_bytes(SAVE_FILE.read_bytes())
            say("Save file exported successfully.", 3.0)
    except Exception as exc:
        say(f"Save export unavailable: {exc}", 4.0)


def import_save_file():
    """Import a previously exported Everdeep JSON save and load it."""
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk(); root.withdraw(); root.attributes("-topmost", True)
        path = filedialog.askopenfilename(title="Import Everdeep Save",
            filetypes=[("Everdeep Save", "*.json"), ("All files", "*.*")])
        root.destroy()
        if path:
            candidate = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(candidate, dict) or "world" not in candidate:
                raise ValueError("That file is not an Everdeep world save.")
            temp_import = SAVE_FILE.with_suffix(SAVE_FILE.suffix + ".import.tmp")
            temp_import.write_text(json.dumps(candidate, allow_nan=False), encoding="utf-8")
            if SAVE_FILE.exists():
                backup_path = SAVE_FILE.with_suffix(SAVE_FILE.suffix + ".preimport.bak")
                suffix = 1
                while backup_path.exists():
                    backup_path = SAVE_FILE.with_suffix(SAVE_FILE.suffix + f".preimport.{suffix}.bak")
                    suffix += 1
                backup_path.write_bytes(SAVE_FILE.read_bytes())
            temp_import.replace(SAVE_FILE)
            load_game()
            say("Save file imported successfully.", 3.0)
    except Exception as exc:
        say(f"Save import failed: {exc}", 4.0)


def load_game():
    global world, surface_map, tree_layer, tree_canopy_layer, background_layer, biome_map, player, player_sub_x, player_sub_y, inventory, health, hunger
    global world_time, has_pickaxe, resources, HOTBAR, chest_inventories, equipped_slots, tool_durability, starvation_timer, starvation_damage_tick
    global inventory_open, open_chest_pos, furnace_open, game_over, pause_menu_open, auto_save_timer, player_placed_cacti, crop_growth
    global armor_slots, offhand_slot, tree_regrowth, creative_mode, respawn_point, dropped_items
    global generated_discovery_sites, discovered_sites, journal_open, _journal_scan_timer
    global generated_facades, structure_loot_claimed, interior_state, journal_text, journal_cursor, journal_scroll

    if not SAVE_FILE.exists():
        say("No save file found.")
        return False
    try:
        data = json.loads(SAVE_FILE.read_text(encoding="utf-8"))
        loaded_world = data.get("world")
        if not isinstance(loaded_world, list) or len(loaded_world) != WORLD_H:
            raise ValueError("Save has a different or invalid world size.")
        if any(not isinstance(row, list) or len(row) != WORLD_W for row in loaded_world):
            raise ValueError("Save has a different or invalid world size.")
        valid_block_ids = set(BLOCKS)
        if any(type(block) is not int or block not in valid_block_ids for row in loaded_world for block in row):
            raise ValueError("Save contains an unknown block ID.")
        loaded_tree = data.get("tree_layer")
        if loaded_tree is None:
            loaded_tree = [[AIR for _ in range(WORLD_W)] for _ in range(WORLD_H)]
        if (not isinstance(loaded_tree, list) or len(loaded_tree) != WORLD_H
                or any(not isinstance(row, list) or len(row) != WORLD_W for row in loaded_tree)):
            raise ValueError("Save contains an invalid scenery layer.")
        if any(type(block) is not int or block not in valid_block_ids for row in loaded_tree for block in row):
            raise ValueError("Save scenery contains an unknown block ID.")
        loaded_biomes = data.get("biome_map", [biome_at_x(x) for x in range(WORLD_W)])
        if not isinstance(loaded_biomes, list) or len(loaded_biomes) != WORLD_W:
            raise ValueError("Save contains an invalid biome map.")
        loaded_player = data.get("player")
        if not isinstance(loaded_player, list) or len(loaded_player) != 2:
            raise ValueError("Save contains an invalid player position.")
        player_sub_x, player_sub_y = float(loaded_player[0]), float(loaded_player[1])
        if not math.isfinite(player_sub_x) or not math.isfinite(player_sub_y):
            raise ValueError("Save contains a non-finite player position.")
        world = loaded_world
        tree_layer = loaded_tree
        raw_canopy = data.get("tree_canopy_layer")
        if (isinstance(raw_canopy, list) and len(raw_canopy) == WORLD_H
                and all(isinstance(row, list) and len(row) == WORLD_W for row in raw_canopy)
                and all(type(block) is int and block in valid_block_ids for row in raw_canopy for block in row)):
            tree_canopy_layer = raw_canopy
        else:
            # Old saves did not have an overlay layer; their foliage remains intact.
            tree_canopy_layer = [[AIR for _ in range(WORLD_W)] for _ in range(WORLD_H)]
        biome_map = loaded_biomes
        raw_sites = data.get("discovery_sites", [])
        generated_discovery_sites = []
        if isinstance(raw_sites, list):
            for site in raw_sites:
                if not isinstance(site, dict) or not site.get("id"):
                    continue
                try:
                    sx, sy = int(site.get("x", -1)), int(site.get("y", -1))
                except (TypeError, ValueError, OverflowError):
                    continue
                if 0 <= sx < WORLD_W and 0 <= sy < WORLD_H:
                    generated_discovery_sites.append({
                        "id": str(site["id"]),
                        "title": str(site.get("title", "Unknown discovery")),
                        "x": sx, "y": sy,
                    })
        raw_discovered = data.get("discovered_sites", [])
        valid_site_ids = {site["id"] for site in generated_discovery_sites}
        discovered_sites = (
            {str(value) for value in raw_discovered if isinstance(value, str) and value in valid_site_ids}
            if isinstance(raw_discovered, list) else set()
        )
        # V84 adds a freeform notebook and lightweight facade metadata. Missing
        # fields are normal for older V83/V82/V81 saves and receive safe defaults.
        raw_journal = data.get("journal_text", "")
        journal_text = raw_journal[:12000] if isinstance(raw_journal, str) else ""
        journal_cursor = len(journal_text)
        journal_scroll = 0
        raw_facades = data.get("structure_facades", [])
        generated_facades = []
        if isinstance(raw_facades, list):
            for facade in raw_facades[:24]:
                if not isinstance(facade, dict):
                    continue
                try:
                    fx, fy = int(facade.get("door_x", -1)), int(facade.get("door_y", -1))
                except (TypeError, ValueError, OverflowError):
                    continue
                if 0 <= fx < WORLD_W and 0 <= fy < WORLD_H and tree_layer[fy][fx] in (DOOR_CLOSED, DOOR_OPEN):
                    loot = facade.get("loot", [])
                    clean_loot = []
                    if isinstance(loot, list):
                        for entry in loot[:12]:
                            if isinstance(entry, (list, tuple)) and len(entry) == 2:
                                item, amount = entry
                                try:
                                    amount = max(1, min(64, int(amount)))
                                except (TypeError, ValueError, OverflowError):
                                    continue
                                if isinstance(item, int) and item in valid_block_ids:
                                    clean_loot.append([item, amount])
                                elif isinstance(item, str) and item in RESOURCE_ITEMS:
                                    clean_loot.append([item, amount])
                    generated_facades.append({
                        "id": str(facade.get("id", f"facade:{fx}:{fy}"))[:80],
                        "title": str(facade.get("title", "Forgotten Building"))[:80],
                        "style": str(facade.get("style", "wood"))[:24],
                        "door_x": fx, "door_y": fy, "loot": clean_loot,
                        "level": max(0, min(2, int(facade.get("level", 0) or 0))),
                        "repaired": bool(facade.get("repaired", False)),
                        "remodel": max(0, min(2, int(facade.get("remodel", 0) or 0))),
                        "block_house": bool(facade.get("block_house", False)),
                        "built_by_player": bool(facade.get("built_by_player", False)),
                        "base_y": max(8, min(WORLD_H - 2, int(facade.get("base_y", fy + 1) or fy + 1))),
                        "block_tiles": [entry for entry in facade.get("block_tiles", [])[:256]
                                        if isinstance(entry, (list, tuple)) and len(entry) == 3
                                        and type(entry[0]) is int and type(entry[1]) is int
                                        and type(entry[2]) is int and 0 <= entry[0] < WORLD_W
                                        and 0 <= entry[1] < WORLD_H and entry[2] in valid_block_ids],
                        "wall_tiles": [entry for entry in facade.get("wall_tiles", [])[:256]
                                       if isinstance(entry, (list, tuple)) and len(entry) == 3
                                       and type(entry[0]) is int and type(entry[1]) is int
                                       and type(entry[2]) is int and 0 <= entry[0] < WORLD_W
                                       and 0 <= entry[1] < WORLD_H and entry[2] in valid_block_ids],
                    })
        raw_claimed = data.get("structure_loot_claimed", [])
        valid_facade_ids = {f["id"] for f in generated_facades}
        structure_loot_claimed = ({v for v in raw_claimed if isinstance(v, str) and v in valid_facade_ids}
                                  if isinstance(raw_claimed, list) else set())
        interior_state = None
        journal_open = False
        _journal_scan_timer = 0.0
        spawn_ocean_fish_entities()
        raw_surface_map = data.get("surface_map")
        if (isinstance(raw_surface_map, list) and len(raw_surface_map) == WORLD_W
                and all(type(v) is int and 0 <= v < WORLD_H for v in raw_surface_map)):
            surface_map = raw_surface_map
        else:
            # Older saves did not persist the terrain profile. Reconstruct it while
            # ignoring already-recorded house blocks so roofs are not mistaken for land.
            recorded_house_tiles = {
                (int(entry[0]), int(entry[1]))
                for facade in generated_facades for entry in facade.get("block_tiles", [])
                if isinstance(entry, (list, tuple)) and len(entry) == 3
                and type(entry[0]) is int and type(entry[1]) is int
            }
            rebuilt_surface = []
            for sx in range(WORLD_W):
                sy = next((yy for yy in range(WORLD_H)
                           if (sx, yy) not in recorded_house_tiles
                           and world[yy][sx] not in (AIR, WATER)), WORLD_H - 2)
                rebuilt_surface.append(sy)
            surface_map = rebuilt_surface
        raw_background = data.get("background_layer")
        if (isinstance(raw_background, list) and len(raw_background) == WORLD_H
                and all(isinstance(row, list) and len(row) == WORLD_W for row in raw_background)
                and all(type(block) is int and block in valid_block_ids for row in raw_background for block in row)):
            background_layer = raw_background
        else:
            background_layer = [[AIR for _ in range(WORLD_W)] for _ in range(WORLD_H)]
        if int(data.get("background_layer_version", 0) or 0) < 1:
            # One-time upgrade for earlier saves: preserve the foreground world
            # and create the mineable cave wall layer behind it.
            for bx in range(WORLD_W):
                surface_y = surface_map[bx] if bx < len(surface_map) else 27
                for by in range(max(0, surface_y + 2), WORLD_H - 1):
                    front = world[by][bx]
                    background_layer[by][bx] = (
                        STONE if front in (STONE, COBBLESTONE, COAL, IRON_ORE, GOLD_ORE, DIAMOND_ORE) or by > surface_y + 5
                        else SANDSTONE if front in (SAND, SANDSTONE)
                        else SNOW_BLOCK if front in (SNOW_BLOCK, SNOW_LAYER)
                        else DIRT
                    )
        # V89 migration: replace older sprite-only house facades with real world blocks.
        # This is safe for old saves because the former facade occupied only empty air
        # above the terrain and a single scenery-layer door anchor.
        for facade in generated_facades:
            if not facade.get("block_house") or not facade.get("block_tiles"):
                if "base_y" not in facade or facade.get("base_y") == facade.get("door_y", -1) + 1:
                    fx = int(facade.get("door_x", 0))
                    if 0 <= fx < len(surface_map):
                        lo, hi = max(0, fx - 3), min(len(surface_map), fx + 4)
                        facade["base_y"] = int(min(surface_map[lo:hi]))
                facade["block_tiles"] = []
                facade["wall_tiles"] = []
                _stamp_house_blocks_into(world, tree_layer, background_layer, facade, surface_map, clear_old=False)
        player.size = (PLAYER_W, PLAYER_H)
        player_sub_x = max(0.0, min(WORLD_W * TILE - player.width, player_sub_x))
        player_sub_y = max(0.0, min(WORLD_H * TILE - player.height, player_sub_y))
        player.x, player.y = round(player_sub_x), round(player_sub_y)
        inventory = {b: 0 for b in BLOCKS}
        raw_inventory = data.get("inventory", {})
        if not isinstance(raw_inventory, dict):
            raise ValueError("Save contains an invalid inventory.")
        for k, v in raw_inventory.items():
            try:
                block_id, count = int(k), int(v)
            except (TypeError, ValueError):
                continue
            if block_id in BLOCKS and count >= 0:
                inventory[block_id] = count
        health = max(0.0, min(100.0, float(data["health"])))
        hunger = max(0.0, min(100.0, float(data["hunger"])))
        if not math.isfinite(health) or not math.isfinite(hunger):
            raise ValueError("Save contains invalid health or hunger values.")
        starvation_timer = max(0.0, float(data.get("starvation_timer", 0.0)))
        starvation_damage_tick = max(0.0, float(data.get("starvation_damage_tick", 0.0)))
        raw_world_time = float(data["world_time"])
        if not math.isfinite(raw_world_time):
            raise ValueError("Save contains an invalid world time.")
        world_time = raw_world_time % 1.0
        creative_mode = bool(data.get("creative_mode", False))
        dropped_items = []
        for entry in data.get("dropped_items", []):
            if not isinstance(entry, dict) or "item" not in entry:
                continue
            item = entry.get("item")
            if isinstance(item, str):
                if item in {"timber_house_kit", "stone_house_kit", "sandstone_house_kit"}:
                    continue
            elif type(item) is int and item in BLOCKS and item != AIR:
                pass
            else:
                continue
            clean_drop = {
                "item": item, "count": max(1, int(entry.get("count", 1))),
                "x": float(entry.get("x", 0.0)), "y": float(entry.get("y", 0.0)),
                "vx": float(entry.get("vx", 0.0)), "vy": float(entry.get("vy", 0.0)),
                "life": max(0.0, float(entry.get("life", 180.0))),
                "phase": float(entry.get("phase", 0.0)),
            }
            if all(math.isfinite(clean_drop[k]) for k in ("x", "y", "vx", "vy", "life", "phase")):
                dropped_items.append(clean_drop)
        raw_spawn = data.get("respawn_point")
        respawn_point = raw_spawn if isinstance(raw_spawn, list) and len(raw_spawn) == 2 else None
        has_pickaxe = bool(data["has_pickaxe"])
        resources = {k: 0 for k in RESOURCE_ITEMS}
        raw_resources = data.get("resources", {})
        if isinstance(raw_resources, dict):
            for k, v in raw_resources.items():
                if k in resources:
                    try:
                        count = int(v)
                    except (TypeError, ValueError):
                        continue
                    if count >= 0:
                        resources[k] = count
        raw_durability = data.get("tool_durability", {})
        tool_durability = {}
        if isinstance(raw_durability, dict):
            for k, v in raw_durability.items():
                if k in TOOL_MAX_DURABILITY:
                    try:
                        tool_durability[k] = max(0, min(TOOL_MAX_DURABILITY[k], int(v)))
                    except (TypeError, ValueError):
                        pass
        for k in RESOURCE_ITEMS:
            if is_tool_item(k) and resources.get(k, 0) > 0:
                ensure_tool_durability(k)
        # Safe V51 -> V52 migration: migrate FENCE, CHEST, CRAFTING_TABLE, FURNACE
        # placed on the foreground world layer onto the tree layer while keeping coordinates/contents intact.
        for my in range(WORLD_H):
            for mx in range(WORLD_W):
                wb = world[my][mx]
                if wb in (FENCE, CHEST, CRAFTING_TABLE, FURNACE):
                    if tree_layer[my][mx] == AIR:
                        tree_layer[my][mx] = wb
                        world[my][mx] = AIR

        # Safe V51 -> V52 9-slot to 8-slot hotbar migration:
        # Slot 9 (index 8) items remain safely inside inventory/resources and appear in the backpack.
        loaded_hb = data.get("hotbar", [None for _ in range(HOTBAR_SLOTS)])
        if not isinstance(loaded_hb, list):
            loaded_hb = []
        migrated_overflow = None
        if len(loaded_hb) > HOTBAR_SLOTS:
            ninth = loaded_hb[HOTBAR_SLOTS]
            if (isinstance(ninth, int) and ninth in BLOCKS and ninth != AIR) or (isinstance(ninth, str) and ninth in RESOURCE_ITEMS):
                migrated_overflow = ninth
        HOTBAR = []
        for item in (loaded_hb + [None] * HOTBAR_SLOTS)[:HOTBAR_SLOTS]:
            valid = (isinstance(item, int) and item in BLOCKS) or (isinstance(item, str) and item in RESOURCE_ITEMS)
            HOTBAR.append(item if valid else None)
        if migrated_overflow is not None and migrated_overflow not in HOTBAR:
            # Put overflow item into an empty hotbar slot if available; otherwise it remains in backpack.
            for hi in range(HOTBAR_SLOTS):
                if HOTBAR[hi] is None:
                    HOTBAR[hi] = migrated_overflow
                    break
        if selected_slot >= HOTBAR_SLOTS:
            globals()["selected_slot"] = HOTBAR_SLOTS - 1
        def restore_saved_slot(raw_slot):
            if not isinstance(raw_slot, list) or len(raw_slot) != 2:
                return None
            try:
                item = str_to_item_key(raw_slot[0])
                count = int(raw_slot[1])
            except (TypeError, ValueError):
                return None
            if count <= 0:
                return None
            if isinstance(item, int):
                if item not in BLOCKS:
                    return None
            elif item not in RESOURCE_ITEMS:
                return None
            return [item, min(count, max_stack_for(item))]

        raw_eq = data.get("equipped_slots", [])
        if not isinstance(raw_eq, list):
            raw_eq = []
        equipped_slots = [restore_saved_slot(s) for s in raw_eq[:EQUIPPED_SLOT_COUNT]]
        while len(equipped_slots) < EQUIPPED_SLOT_COUNT:
            equipped_slots.append(None)

        raw_armor = data.get("armor_slots", {})
        armor_slots = {key: None for key in ARMOR_SLOTS}
        if isinstance(raw_armor, dict):
            for key in ARMOR_SLOTS:
                armor_slots[key] = restore_saved_slot(raw_armor.get(key))
        offhand_slot = restore_saved_slot(data.get("offhand_slot"))

        player_placed_cacti = {tuple(p) for p in data.get("placed_cacti", []) if isinstance(p, list) and len(p) == 2}
        saved_settings = data.get("settings")
        if isinstance(saved_settings, dict):
            for k in settings:
                if k in saved_settings:
                    settings[k] = saved_settings[k]
        restored_chests = {}
        raw_chests = data.get("chests", {})
        if isinstance(raw_chests, dict):
            for k, raw_slots in raw_chests.items():
                if not isinstance(raw_slots, list):
                    continue
                try:
                    cx_s, cy_s = (int(v) for v in str(k).split(",", 1))
                    target_size = TOMBSTONE_SLOTS if in_bounds(cx_s, cy_s) and world[cy_s][cx_s] == TOMBSTONE else CHEST_SLOTS
                except (TypeError, ValueError):
                    target_size = CHEST_SLOTS
                slots = [restore_saved_slot(slot) for slot in raw_slots[:target_size]]
                while len(slots) < target_size:
                    slots.append(None)
                restored_chests[str(k)] = slots
        chest_inventories = restored_chests

        crop_growth = {}
        for entry in data.get("crop_growth", []):
            if isinstance(entry, list) and len(entry) == 3:
                cx, cy, timer = int(entry[0]), int(entry[1]), float(entry[2])
                if in_bounds(cx, cy) and math.isfinite(timer) and timer >= 0.0:
                    crop_growth[(cx, cy)] = timer

        tree_regrowth = {}
        raw_regrowth = data.get("tree_regrowth", [])
        if isinstance(raw_regrowth, list):
            for entry in raw_regrowth:
                if isinstance(entry, list) and len(entry) == 4:
                    try:
                        rx, ry = int(entry[0]), int(entry[1])
                        timer, sapling_type = float(entry[2]), int(entry[3])
                    except (TypeError, ValueError):
                        continue
                    if (in_bounds(rx, ry) and math.isfinite(timer) and timer >= 0.0
                            and sapling_type in SAPLING_BLOCKS):
                        tree_regrowth[(rx, ry)] = [timer, sapling_type]

        furnace_inventories.clear()
        raw_furnaces = data.get("furnaces")
        if isinstance(raw_furnaces, dict):
            for fkey, rf in raw_furnaces.items():
                if not isinstance(rf, dict):
                    continue
                rpos = rf.get("pos")
                pos_t = (int(rpos[0]), int(rpos[1])) if isinstance(rpos, list) and len(rpos) == 2 else None
                furnace_inventories[str(fkey)] = {
                    "pos": pos_t,
                    "input": restore_saved_slot(rf.get("input")),
                    "fuel": restore_saved_slot(rf.get("fuel")),
                    "output": restore_saved_slot(rf.get("output")),
                    "progress": max(0.0, min(0.999, float(rf.get("progress", 0.0)))),
                    "burn_left": max(0.0, float(rf.get("burn_left", 0.0))),
                    "burn_max": max(0.0, float(rf.get("burn_max", 0.0))),
                }
        raw_furnace = data.get("furnace", {})
        for slot_name in ("input", "fuel", "output"):
            raw_slot = raw_furnace.get(slot_name) if isinstance(raw_furnace, dict) else None
            furnace_state[slot_name] = restore_saved_slot(raw_slot)
        raw_pos = raw_furnace.get("pos") if isinstance(raw_furnace, dict) else None
        furnace_state["pos"] = (int(raw_pos[0]), int(raw_pos[1])) if isinstance(raw_pos, list) and len(raw_pos) == 2 else None
        furnace_state["progress"] = max(0.0, min(0.999, float(raw_furnace.get("progress", 0.0)))) if isinstance(raw_furnace, dict) else 0.0
        furnace_state["burn_left"] = max(0.0, float(raw_furnace.get("burn_left", 0.0))) if isinstance(raw_furnace, dict) else 0.0
        furnace_state["burn_max"] = max(0.0, float(raw_furnace.get("burn_max", 0.0))) if isinstance(raw_furnace, dict) else 0.0
        if furnace_state["pos"] is not None:
            fkey = f"{furnace_state['pos'][0]},{furnace_state['pos'][1]}"
            if fkey not in furnace_inventories:
                furnace_inventories[fkey] = dict(furnace_state)

        raw_explored = data.get("explored_tiles")
        if isinstance(raw_explored, list) and len(raw_explored) == WORLD_H and all(isinstance(r, list) and len(r) == WORLD_W for r in raw_explored):
            for yy in range(WORLD_H):
                for xx in range(WORLD_W):
                    explored_tiles[yy][xx] = bool(raw_explored[yy][xx])
        else:
            for yy in range(WORLD_H):
                for xx in range(WORLD_W):
                    explored_tiles[yy][xx] = False
        mark_map_dirty()
        update_exploration_visibility(force=True)

        inventory_open = furnace_open = pause_menu_open = False
        auto_save_timer = 0.0
        open_chest_pos = None
        game_over = health <= 0.0
        say("World loaded.")
        return True
    except (OSError, ValueError, KeyError, TypeError) as exc:
        say(f"Could not load save: {exc}")
        return False


# ---------------------------------------------------------------------------
# Open World Exploration & Persistent Minimap / Fullscreen Map
# ---------------------------------------------------------------------------

MINIMAP_W, MINIMAP_H = 156, 96
MINIMAP_MARGIN = 12
EXPLORE_RADIUS = 12


def update_exploration_visibility(force: bool = False):
    global _minimap_dirty, _last_vis_center
    # Startup/menu calls can happen before a world is loaded. Do not query the
    # player until both the world grid and its Rect have been initialized.
    if not globals().get("world") or not globals().get("player"):
        return
    if not explored_tiles or len(explored_tiles) != WORLD_H or any(len(row) != WORLD_W for row in explored_tiles):
        return
    ptx, pty = player_tile_center()
    ptx = max(0, min(WORLD_W - 1, ptx))
    pty = max(0, min(WORLD_H - 1, pty))
    if not force and _last_vis_center == (ptx, pty):
        return
    _last_vis_center = (ptx, pty)

    newly_explored = False
    min_x = max(0, ptx - EXPLORE_RADIUS)
    max_x = min(WORLD_W - 1, ptx + EXPLORE_RADIUS)
    min_y = max(0, pty - EXPLORE_RADIUS)
    max_y = min(WORLD_H - 1, pty + EXPLORE_RADIUS)

    for ty in range(min_y, max_y + 1):
        row_e = explored_tiles[ty]
        for tx in range(min_x, max_x + 1):
            dx, dy = tx - ptx, ty - pty
            # A rounded discovery radius prevents the old square reveal from
            # exposing large underground regions through solid walls.
            if dx * dx + dy * dy > EXPLORE_RADIUS * EXPLORE_RADIUS:
                continue
            if not row_e[tx]:
                row_e[tx] = True
                newly_explored = True

    if newly_explored:
        _minimap_dirty = True


def mark_map_dirty():
    global _minimap_dirty, _last_vis_center
    _minimap_dirty = True
    _last_vis_center = None


def _tile_map_color(tx: int, ty: int) -> tuple[int, int, int]:
    w_b = world[ty][tx]
    t_b = tree_canopy_layer[ty][tx] if tree_canopy_layer[ty][tx] != AIR else tree_layer[ty][tx]
    if w_b == AIR:
        if t_b in WOOD_BLOCKS:
            return (138, 98, 52) if t_b != BIRCH_WOOD else (222, 214, 206)
        if t_b in LEAVES_BLOCKS:
            return (74, 122, 76) if t_b != SPRUCE_LEAVES else (58, 102, 68)
        if t_b == CACTUS:
            return (74, 132, 56)
        if t_b in (CHEST, CRAFTING_TABLE, FURNACE, FENCE, LADDER, WOOD_WALL, STONE_WALL):
            return BLOCKS.get(t_b, {}).get("color", (140, 120, 86))
        if ty < surface_map[tx]:
            return (122, 178, 232)
        return (28, 24, 34)
    if w_b in (COAL, IRON_ORE, GOLD_ORE, DIAMOND_ORE):
        return {
            COAL: (42, 40, 48),
            IRON_ORE: (214, 178, 152),
            GOLD_ORE: (248, 208, 62),
            DIAMOND_ORE: (76, 232, 222),
        }[w_b]
    col = BLOCKS.get(w_b, {}).get("color", (104, 102, 110))
    return col


def _rebuild_minimap_surface() -> pygame.Surface:
    global _minimap_surf, _minimap_dirty
    surf = pygame.Surface((WORLD_W, WORLD_H))
    surf.fill((12, 13, 18))
    for ty in range(WORLD_H):
        row_e = explored_tiles[ty]
        for tx in range(WORLD_W):
            if row_e[tx]:
                surf.set_at((tx, ty), _tile_map_color(tx, ty))
    _minimap_surf = pygame.transform.scale(surf, (MINIMAP_W, MINIMAP_H))
    _minimap_dirty = False
    return _minimap_surf


def draw_minimap():
    if in_start_menu or full_map_open or not settings.get("show_minimap", True):
        return
    global _minimap_refresh_timer
    if _minimap_dirty or _minimap_surf is None:
        _minimap_refresh_timer = 0.0
        _rebuild_minimap_surface()

    box_x = SCREEN_W - MINIMAP_W - MINIMAP_MARGIN
    box_y = MINIMAP_MARGIN + 22
    frame_rect = pygame.Rect(box_x - 4, box_y - 4, MINIMAP_W + 8, MINIMAP_H + 22)
    pygame.draw.rect(screen, (22, 24, 30), frame_rect)
    pygame.draw.rect(screen, (120, 126, 140), frame_rect, 2)

    screen.blit(_minimap_surf, (box_x, box_y))

    px_ratio = MINIMAP_W / max(1, WORLD_W)
    py_ratio = MINIMAP_H / max(1, WORLD_H)
    pmx = int(box_x + (player.centerx / TILE) * px_ratio)
    pmy = int(box_y + (player.centery / TILE) * py_ratio)
    pygame.draw.rect(screen, (255, 68, 68), (pmx - 2, pmy - 2, 5, 5))
    pygame.draw.rect(screen, (255, 255, 255), (pmx - 2, pmy - 2, 5, 5), 1)

    lbl = SMALL.render("MAP [M]", True, (225, 232, 242))
    screen.blit(lbl, (box_x + 2, box_y + MINIMAP_H + 2))
    global _journal_button_rect
    _journal_button_rect = pygame.Rect(box_x + MINIMAP_W - 88, box_y + MINIMAP_H + 23, 88, 25)
    mx, my = pygame.mouse.get_pos()
    hover = _journal_button_rect.collidepoint(mx, my)
    pygame.draw.rect(screen, (29, 25, 23), _journal_button_rect.inflate(4, 4))
    pygame.draw.rect(screen, (104, 75, 49) if not hover else (133, 101, 62), _journal_button_rect)
    pygame.draw.rect(screen, (211, 184, 132), _journal_button_rect, 2)
    pygame.draw.line(screen, (236, 215, 170), (_journal_button_rect.x + 5, _journal_button_rect.y + 3),
                     (_journal_button_rect.right - 5, _journal_button_rect.y + 3), 1)
    jlabel = SMALL.render("JOURNAL", True, (246, 228, 190))
    screen.blit(jlabel, (_journal_button_rect.centerx - jlabel.get_width() // 2,
                         _journal_button_rect.centery - jlabel.get_height() // 2))


def open_fullscreen_map():
    global full_map_open, full_map_pan_x, full_map_pan_y, full_map_zoom
    if inventory_open or furnace_open or pause_menu_open:
        return
    full_map_open = True
    full_map_zoom = max(3.0, min(10.0, full_map_zoom))
    full_map_pan_x = float(player.centerx / TILE)
    full_map_pan_y = float(player.centery / TILE)
    _rebuild_minimap_surface()


def close_fullscreen_map():
    global full_map_open
    full_map_open = False


def draw_fullscreen_map():
    if not full_map_open:
        return
    overlay = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
    overlay.fill((10, 12, 18, 220))
    screen.blit(overlay, (0, 0))

    panel = pygame.Rect(48, 42, SCREEN_W - 96, SCREEN_H - 84)
    _draw_mc_panel(screen, panel, fill=(32, 36, 46))

    view = panel.inflate(-24, -56).move(0, 14)
    pygame.draw.rect(screen, (10, 12, 16), view)
    pygame.draw.rect(screen, (95, 102, 118), view, 2)

    px_tile = max(2, int(round(full_map_zoom)))
    cols_vis = max(1, view.width // px_tile)
    rows_vis = max(1, view.height // px_tile)

    start_tx = int(round(full_map_pan_x - cols_vis / 2.0))
    start_ty = int(round(full_map_pan_y - rows_vis / 2.0))
    start_tx = max(-cols_vis // 2, min(WORLD_W - cols_vis // 2, start_tx))
    start_ty = max(-rows_vis // 2, min(WORLD_H - rows_vis // 2, start_ty))

    clip_prev = screen.get_clip()
    screen.set_clip(view)
    for ry in range(rows_vis + 1):
        ty = start_ty + ry
        if ty < 0 or ty >= WORLD_H:
            continue
        row_e = explored_tiles[ty]
        for rx in range(cols_vis + 1):
            tx = start_tx + rx
            if tx < 0 or tx >= WORLD_W:
                continue
            if not row_e[tx]:
                continue
            col = _tile_map_color(tx, ty)
            pygame.draw.rect(screen, col, (view.x + rx * px_tile, view.y + ry * px_tile, px_tile, px_tile))

    ptx = player.centerx / TILE
    pty = player.centery / TILE
    p_sx = view.x + int((ptx - start_tx) * px_tile)
    p_sy = view.y + int((pty - start_ty) * px_tile)
    pygame.draw.rect(screen, (255, 64, 64), (p_sx - 4, p_sy - 4, 8, 8))
    pygame.draw.rect(screen, (255, 255, 255), (p_sx - 4, p_sy - 4, 8, 8), 2)
    screen.set_clip(clip_prev)

    title = FONT.render(f"WORLD MAP  (Zoom: {px_tile}x)", True, (245, 245, 250))
    screen.blit(title, (panel.x + 14, panel.y + 12))
    info = SMALL.render("WASD/Arrows: Pan   -/+: Zoom   M/Esc: Close", True, (205, 214, 228))
    screen.blit(info, (panel.right - info.get_width() - 14, panel.y + 16))


# ---------------------------------------------------------------------------
# Ocean fish entities
# ---------------------------------------------------------------------------

fish_entities = []


def spawn_ocean_fish_entities():
    """Populate the western ocean with autonomous fish, not decorative block tiles."""
    global fish_entities
    fish_entities = []
    ocean_cols = [x for x in range(min(WORLD_W, 18)) if biome_map[x] == "ocean"]
    if not ocean_cols:
        return
    left_x, right_x = min(ocean_cols), max(ocean_cols)
    water_cells = []
    for tx in range(left_x + 1, right_x):
        for ty in range(28, WORLD_H - 2):
            if world[ty][tx] == WATER and world[ty + 1][tx] == WATER:
                water_cells.append((tx, ty))
    if not water_cells:
        return
    rng = random.Random(70070)
    count = min(9, max(4, len(water_cells) // 12))
    for _ in range(count):
        tx, ty = rng.choice(water_cells)
        fish_entities.append({
            "x": float(tx * TILE + rng.randint(4, TILE - 12)),
            "y": float(ty * TILE + rng.randint(5, TILE - 10)),
            "dir": rng.choice((-1, 1)),
            "speed": rng.uniform(18.0, 34.0),
            "phase": rng.uniform(0.0, math.tau),
            "base_y": float(ty * TILE + rng.randint(6, TILE - 8)),
            "left": float(left_x * TILE + 8),
            "right": float((right_x + 1) * TILE - 8),
            "alive": True,
        })


def update_fish_entities(dt):
    # Clamp large frame deltas after stalls so fish cannot teleport across the ocean.
    dt = min(max(float(dt), 0.0), 0.05)
    for fish in fish_entities:
        if not fish.get("alive", True):
            continue
        fish["phase"] += dt * 2.4
        fish["x"] += fish["dir"] * fish["speed"] * dt
        if fish["x"] < fish["left"]:
            fish["x"] = fish["left"]
            fish["dir"] = 1
        elif fish["x"] > fish["right"]:
            fish["x"] = fish["right"]
            fish["dir"] = -1
        fish["y"] = fish["base_y"] + math.sin(fish["phase"]) * 3.0
        # Keep the entity inside water if it passes over an uneven seabed.
        tx, ty = int(fish["x"] // TILE), int(fish["y"] // TILE)
        if not (in_bounds(tx, ty) and world[ty][tx] == WATER):
            fish["dir"] *= -1
            fish["x"] += fish["dir"] * 5.0


def draw_fish_entity(surface, fish, x, y):
    facing_left = fish["dir"] < 0
    sprite = pygame.Surface((24, 14), pygame.SRCALPHA)
    # Tail, body, belly, dorsal fin, eye: crisp side-view pixel-art fish.
    pygame.draw.polygon(sprite, (205, 119, 62), [(3, 7), (0, 3), (0, 11)])
    pygame.draw.ellipse(sprite, (239, 157, 79), (3, 3, 17, 9))
    pygame.draw.ellipse(sprite, (255, 204, 119), (6, 8, 10, 3))
    pygame.draw.polygon(sprite, (214, 126, 65), [(9, 4), (12, 0), (15, 4)])
    pygame.draw.line(sprite, (255, 224, 160), (7, 5), (15, 5), 1)
    pygame.draw.circle(sprite, (35, 42, 52), (17, 6), 1)
    if facing_left:
        sprite = pygame.transform.flip(sprite, True, False)
    surface.blit(sprite, (x, y))


# ---------------------------------------------------------------------------
# Animal & Hostile AI + Arrows
# ---------------------------------------------------------------------------

def _unstick_rect_from_solids(rect, sub_x, sub_y):
    if not colliding_tiles(rect):
        return sub_x, sub_y
    for lift in range(1, TILE + 4):
        test = rect.move(0, -lift)
        if not colliding_tiles(test):
            return float(test.x), float(test.y)
    return sub_x, sub_y


def update_animals(dt):
    spawn_daytime_animals(dt)
    day_now = is_daytime_now()
    for animal in animals:
        if not animal["alive"]:
            continue
        animal["spawn_pop"] = max(0.0, animal.get("spawn_pop", 0.0) - dt)
        animal["hit_flash"] = max(0.0, animal.get("hit_flash", 0.0) - dt)
        w, h = animal["w"], animal["h"]
        rect = pygame.Rect(round(animal["sub_x"]), round(animal["sub_y"]), w, h)
        animal["sub_x"], animal["sub_y"] = _unstick_rect_from_solids(rect, animal["sub_x"], animal["sub_y"])
        rect.topleft = (round(animal["sub_x"]), round(animal["sub_y"]))

        move_dir = 0
        speed = 0.0
        animal_in_water = rect_touches_water(rect)
        sheltered = False
        if weather_state in ("rain", "storm") and not animal_in_water:
            atx = max(0, min(WORLD_W - 1, rect.centerx // TILE))
            aty = max(1, min(WORLD_H - 1, rect.top // TILE))
            # A nearby solid ceiling or dense canopy counts as simple shelter.
            sheltered = any(solid_at(atx + ox, aty - oy) for ox in (0, -1, 1) for oy in (1, 2))
            if not sheltered:
                sheltered = any(tree_canopy_layer[yy][xx] in LEAVES_BLOCKS
                    for yy in range(max(0, aty - 3), aty)
                    for xx in range(max(0, atx - 1), min(WORLD_W, atx + 2)))
        if sheltered:
            animal["shelter_pause"] = max(float(animal.get("shelter_pause", 0.0)), 0.8)
        else:
            animal["shelter_pause"] = max(0.0, float(animal.get("shelter_pause", 0.0)) - dt)
        if animal_in_water:
            preferred = animal.get("roam_dir", 1) or 1
            move_dir = _entity_water_escape_direction(rect, preferred)
            speed = 88.0
            animal["vel_y"] = min(animal.get("vel_y", 0.0), -105.0)
            animal["roam_dir"] = move_dir
        elif animal["flee_timer"] > 0:
            animal["flee_timer"] = max(0.0, animal["flee_timer"] - dt)
            move_dir = animal["flee_dir"]
            speed = 132.0
        elif animal.get("shelter_pause", 0.0) > 0.0:
            # Animals settle briefly under cover instead of pacing in bad weather.
            animal["shelter_pause"] = max(0.0, animal["shelter_pause"] - dt)
            move_dir = 0
            speed = 0.0
        elif day_now:
            animal["roam_timer"] -= dt
            if animal["roam_timer"] <= 0.0:
                if weather_state in ("rain", "storm"):
                    # Animals pause more often and move less during rough weather,
                    # using the existing lightweight roaming state.
                    animal["roam_dir"] = random.choice([0, 0, 0, -1, 1])
                    animal["roam_timer"] = random.uniform(2.0, 4.2)
                else:
                    animal["roam_dir"] = random.choice([-1, 0, 0, 1])
                    animal["roam_timer"] = random.uniform(1.2, 3.2)
            move_dir = animal["roam_dir"]
            speed = (20.0 if weather_state in ("rain", "storm") else 42.0) if move_dir != 0 else 0.0

        if not animal_in_water and move_dir and _entity_water_ahead(rect, move_dir):
            move_dir = -move_dir
            animal["roam_dir"] = move_dir
            if animal.get("flee_timer", 0.0) > 0.0:
                animal["flee_dir"] = move_dir
        if move_dir != 0 and speed > 0.0:
            animal["roam_dir"] = move_dir
            animal["anim_t"] += dt * (14.0 if animal["flee_timer"] > 0 else 6.5)
            old_sub_x = animal["sub_x"]
            animal["sub_x"] = max(0.0, min(float(WORLD_W * TILE - w), old_sub_x + move_dir * speed * dt))
            rect.x = round(animal["sub_x"])
            if rect_touches_water(rect) and not animal_in_water:
                animal["sub_x"] = old_sub_x
                rect.x = round(old_sub_x)
                animal["roam_dir"] = -move_dir
                if animal.get("flee_timer", 0.0) > 0.0:
                    animal["flee_dir"] = -move_dir
                hits_x = []
            else:
                hits_x = colliding_tiles(rect, include_fences=True)
            if hits_x:
                # Check if any hit is a fence barrier; animals must NEVER jump over fences.
                hit_fence = any(
                    is_fence_at(h.x // TILE, h.y // TILE)
                    or is_fence_at(h.x // TILE, h.y // TILE + 1)
                    for h in hits_x
                )
                if (not hit_fence and animal.get("on_ground", False)
                        and not colliding_tiles(rect.move(0, -TILE - 2), include_fences=True)):
                    animal["vel_y"] = -390.0
                    animal["on_ground"] = False
                for hit in hits_x:
                    if move_dir > 0 and rect.right > hit.left:
                        rect.right = hit.left
                        animal["sub_x"] = float(rect.x)
                    elif move_dir < 0 and rect.left < hit.right:
                        rect.left = hit.right
                        animal["sub_x"] = float(rect.x)
                if animal.get("flee_timer", 0.0) <= 0.0:
                    animal["roam_dir"] = -move_dir
                elif hit_fence:
                    # Turn away smoothly from fence when fleeing to avoid jittering against it.
                    animal["flee_dir"] = -move_dir
                    animal["roam_dir"] = -move_dir
        else:
            animal["anim_t"] += dt * 1.2

        animal["vel_y"] = min(animal["vel_y"] + GRAVITY * dt, 1250.0)
        animal["sub_y"] += animal["vel_y"] * dt
        rect.y = round(animal["sub_y"])
        animal["on_ground"] = False
        for hit in colliding_tiles(rect, include_fences=False):
            if animal["vel_y"] > 0 and rect.bottom > hit.top:
                rect.bottom = hit.top
                animal["sub_y"] = float(rect.y)
                animal["vel_y"] = 0.0
                animal["on_ground"] = True
            elif animal["vel_y"] < 0 and rect.top < hit.bottom:
                rect.top = hit.bottom
                animal["sub_y"] = float(rect.y)
                animal["vel_y"] = 0.0

        animal["x"], animal["y"] = rect.x, rect.y


def update_hostiles(dt):
    spawn_hostile_mobs(dt)
    for mob in hostiles:
        if not mob["alive"]:
            continue
        mob["hit_flash"] = max(0.0, mob.get("hit_flash", 0.0) - dt)
        mob["burn_flash"] = max(0.0, mob.get("burn_flash", 0.0) - dt)
        mob["attack_cd"] = max(0.0, mob.get("attack_cd", 0.0) - dt)
        if mob["kind"] in ("zombie", "skeleton") and is_daytime_now() and weather_state not in ("rain", "storm"):
            mtx = max(0, min(WORLD_W - 1, int((mob["x"] + mob["w"] / 2) // TILE)))
            mty = max(0, int(mob["y"] // TILE))
            exposed = mty <= surface_map[mtx] - 2
            if exposed:
                mob["sun_burn_tick"] = mob.get("sun_burn_tick", 0.0) - dt
                if mob["sun_burn_tick"] <= 0.0:
                    mob["sun_burn_tick"] = 1.0
                    mob["hp"] -= 1
                    mob["burn_flash"] = 0.9
                    if mob["hp"] <= 0:
                        mob["alive"] = False
                        if mob["kind"] == "zombie":
                            collect_resource("rotten_flesh", 1)
                        else:
                            collect_resource("bone", 1)
                            collect_resource("arrow", 1)
                        say(f"{mob['kind'].title()} burned in the sunlight!")
                        continue
            else:
                mob["sun_burn_tick"] = min(1.0, mob.get("sun_burn_tick", 0.0))

        mob["hop_cd"] = max(0.0, mob.get("hop_cd", 0.0) - dt)
        mob["anim_t"] += dt * 8.0

        dx = player.centerx - (mob["sub_x"] + mob["w"] / 2)
        dy = player.centery - (mob["sub_y"] + mob["h"] / 2)
        dist = math.hypot(dx, dy)
        move_dir = (1 if dx > 4 else (-1 if dx < -4 else 0)) if dist < TILE * 11 else mob["dir"]
        if move_dir != 0:
            mob["dir"] = move_dir

        if mob["kind"] == "skeleton" and dist < TILE * 10.0 and abs(dy) < TILE * 4.5:
            mob["bow_draw"] = min(1.0, mob.get("bow_draw", 0.0) + dt * 1.4)
        else:
            mob["bow_draw"] = max(0.0, mob.get("bow_draw", 0.0) - dt * 2.0)

        if mob["kind"] == "slime":
            if mob.get("on_ground", False) and mob["hop_cd"] <= 0.0:
                mob["vel_y"] = -380.0
                mob["on_ground"] = False
                mob["hop_cd"] = random.uniform(0.85, 1.45)
            vx = move_dir * mob["speed"] if not mob.get("on_ground", False) else 0.0
        elif mob["kind"] == "skeleton" and dist < TILE * 6.5:
            vx = 0.0
        else:
            vx = move_dir * mob["speed"]
        mob["walk_vx"] = vx

        w, h = mob["w"], mob["h"]
        rect = pygame.Rect(round(mob["sub_x"]), round(mob["sub_y"]), w, h)
        mob_in_water = rect_touches_water(rect)
        if mob_in_water:
            escape_dir = _entity_water_escape_direction(rect, mob.get("dir", 1))
            vx = escape_dir * min(float(mob["speed"]), 105.0)
            mob["dir"] = escape_dir
            mob["vel_y"] = min(mob.get("vel_y", 0.0), -115.0)
            mob["walk_vx"] = vx
        elif vx and _entity_water_ahead(rect, 1 if vx > 0 else -1):
            vx = 0.0
            mob["walk_vx"] = 0.0
            mob["dir"] = -mob["dir"]
        mob["sub_x"] = max(0.0, min(float(WORLD_W * TILE - w), mob["sub_x"] + vx * dt))
        rect.x = round(mob["sub_x"])
        if rect_touches_water(rect) and not mob_in_water:
            mob["sub_x"] = max(0.0, min(float(WORLD_W * TILE - w), mob["sub_x"] - vx * dt))
            rect.x = round(mob["sub_x"])
            mob["dir"] = -mob["dir"]
            mob["walk_vx"] = 0.0
            vx = 0.0
            hits_x = []
        else:
            hits_x = colliding_tiles(rect)
        if hits_x:
            # Step-jump a full block when grounded and there is room above it.
            # Trigger before horizontal collision resolution so mobs don't simply
            # turn around at the base of a ledge.
            jump_clearance = rect.move(0, -TILE - 2)
            if mob.get("on_ground", False) and not colliding_tiles(jump_clearance):
                mob["vel_y"] = -405.0
                mob["on_ground"] = False
            for hit in hits_x:
                if vx > 0 and rect.right > hit.left:
                    rect.right = hit.left
                    mob["sub_x"] = float(rect.x)
                elif vx < 0 and rect.left < hit.right:
                    rect.left = hit.right
                    mob["sub_x"] = float(rect.x)

        mob["vel_y"] = min(mob["vel_y"] + GRAVITY * dt, 1250.0)
        mob["sub_y"] += mob["vel_y"] * dt
        rect.y = round(mob["sub_y"])
        mob["on_ground"] = False
        for hit in colliding_tiles(rect):
            if mob["vel_y"] > 0 and rect.bottom > hit.top:
                rect.bottom = hit.top
                mob["sub_y"] = float(rect.y)
                mob["vel_y"] = 0.0
                mob["on_ground"] = True
            elif mob["vel_y"] < 0 and rect.top < hit.bottom:
                rect.top = hit.bottom
                mob["sub_y"] = float(rect.y)
                mob["vel_y"] = 0.0

        mob["x"], mob["y"] = rect.x, rect.y

        if mob["kind"] == "skeleton" and mob["attack_cd"] <= 0.0 and dist < TILE * 9.5 and abs(dy) < TILE * 4:
            mob["attack_cd"] = 2.05
            mob["bow_draw"] = 0.25
            ang = math.atan2(player.centery - (rect.top + 22), player.centerx - rect.centerx)
            arrows.append({
                "x": float(rect.centerx + (10 if mob["dir"] > 0 else -10)),
                "y": float(rect.top + 22),
                "vx": math.cos(ang) * 340.0,
                "vy": math.sin(ang) * 340.0 - 45.0,
                "life": 2.3,
                "dmg": mob["damage"],
                "from_player": False,
            })
            play_sound("bow")

        if rect.inflate(6, 4).colliderect(player) and mob["attack_cd"] <= 0.0:
            mob["attack_cd"] = 1.0
            apply_player_damage(mob["damage"], f"{mob['kind'].title()} hit you!")

    alive_arrows = []
    for ar in arrows:
        ar["vy"] += 440.0 * dt
        ar["x"] += ar["vx"] * dt
        ar["y"] += ar["vy"] * dt
        ar["life"] -= dt
        atx, aty = int(ar["x"] // TILE), int(ar["y"] // TILE)
        if ar["life"] <= 0 or solid_at(atx, aty):
            continue
        if ar.get("from_player", False):
            hit_something = False
            for mob in hostiles:
                if not mob["alive"]:
                    continue
                mrect = pygame.Rect(round(mob["x"]), round(mob["y"]), mob["w"], mob["h"])
                if mrect.inflate(4, 4).collidepoint(ar["x"], ar["y"]):
                    mob["hp"] -= ar["dmg"]
                    mob["hit_flash"] = 0.18
                    mob["vel_y"] = -220.0
                    play_sound("hit_stone")
                    if mob["hp"] <= 0:
                        mob["alive"] = False
                        play_sound("item_drop")
                        if mob["kind"] == "slime":
                            collect_resource("slimeball", {0: 1, 1: 2, 2: 4}.get(int(mob.get("slime_size", 1)), 1))
                            split_slime_after_death(mob)
                        if mob["kind"] == "zombie":
                            collect_resource("rotten_flesh", 1)
                        elif mob["kind"] == "spider":
                            collect_resource("string", random.randint(1, 3))
                        elif mob["kind"] == "skeleton":
                            collect_resource("bone", 1)
                            collect_resource("arrow", random.randint(1, 2))
                        elif random.random() < 0.5:
                            collect_resource("apple", 1)
                        say(f"Shot {mob['kind'].title()}!")
                    hit_something = True
                    break
            if not hit_something:
                for animal in animals:
                    if not animal["alive"]:
                        continue
                    arect = pygame.Rect(round(animal["x"]), round(animal["y"]), animal["w"], animal["h"])
                    if arect.inflate(4, 4).collidepoint(ar["x"], ar["y"]):
                        animal["hp"] -= ar["dmg"]
                        animal["hit_flash"] = 0.18
                        animal["flee_timer"] = 3.2
                        animal["flee_dir"] = 1 if ar["vx"] >= 0 else -1
                        animal["roam_dir"] = animal["flee_dir"]
                        play_sound("animal_hit")
                        if animal["hp"] <= 0:
                            animal["alive"] = False
                            play_sound("item_drop")
                            drops = _animal_drops(animal)
                            for k_item, amt in drops.items():
                                collect_resource(k_item, amt)
                            say(f"Hunted {animal.get('name', animal['kind'].title())}!")
                        hit_something = True
                        break
            if hit_something:
                continue
        else:
            if player.inflate(-2, -2).collidepoint(ar["x"], ar["y"]):
                apply_player_damage(ar["dmg"], "Shot by Skeleton!")
                continue
        alive_arrows.append(ar)
    arrows[:] = alive_arrows


def draw_arrows_world():
    for ar in arrows:
        ax_p = round(ar["x"] - camera_x)
        ay_p = round(ar["y"] - camera_y)
        if -30 <= ax_p <= SCREEN_W + 30 and -30 <= ay_p <= SCREEN_H + 30:
            ang = math.atan2(ar["vy"], ar["vx"])
            tx_end = ax_p - math.cos(ang) * 14
            ty_end = ay_p - math.sin(ang) * 14
            pygame.draw.line(screen, OUTLINE_COL, (tx_end, ty_end), (ax_p, ay_p), 4)
            pygame.draw.line(screen, (168, 122, 58), (tx_end, ty_end), (ax_p, ay_p), 2)
            pygame.draw.circle(screen, (224, 232, 240), (ax_p, ay_p), 2)
            fletch_x = tx_end - math.cos(ang) * 3
            fletch_y = ty_end - math.sin(ang) * 3
            pygame.draw.circle(screen, (245, 245, 242), (int(fletch_x), int(fletch_y)), 2)


# ---------------------------------------------------------------------------
# Screenshot-Matched Block & Canopy Textures (Exposed Edges Only, No Grid Boxes)
# ---------------------------------------------------------------------------

_BLOCK_TEXTURES: dict[int, pygame.Surface] = {}
_BIOME_BLOCK_TEXTURES: dict[tuple[int, str], pygame.Surface] = {}
_SCALED_BLOCK_TEXTURES: dict[tuple[int, str | None, int, int], pygame.Surface] = {}
_EDGE_MASK_CACHE: dict[tuple[int, bool, bool, bool, bool], pygame.Surface] = {}


def _apply_16x16_dark_outline(tex16: pygame.Surface, outline_col=OUTLINE_COL) -> None:
    opaque = set()
    for y in range(16):
        for x in range(16):
            if tex16.get_at((x, y))[3] > 0:
                opaque.add((x, y))
    for x, y in list(opaque):
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < 16 and 0 <= ny < 16 and (nx, ny) not in opaque:
                tex16.set_at((nx, ny), outline_col)


def _paint_16x16_cutout_block(block: int, tex16: pygame.Surface) -> None:
    def px(x, y, col):
        if 0 <= x < 16 and 0 <= y < 16:
            tex16.set_at((x, y), col)

    def rect(x0, y0, w, h, col):
        for yy in range(y0, y0 + h):
            for xx in range(x0, x0 + w):
                px(xx, yy, col)

    if block == RAIL:
        # Small Alpha-style minecart track: two iron rails over dark wooden ties.
        rect(1, 11, 14, 3, (91, 61, 39))
        rect(2, 12, 12, 1, (143, 96, 57))
        pygame.draw.line(tex16, (61, 66, 72), (2, 5), (13, 5), 2)
        pygame.draw.line(tex16, (61, 66, 72), (2, 9), (13, 9), 2)
        pygame.draw.line(tex16, (191, 198, 201), (2, 4), (13, 4), 1)
        pygame.draw.line(tex16, (164, 174, 180), (2, 8), (13, 8), 1)
        for x in (3, 7, 11):
            pygame.draw.line(tex16, (91, 61, 39), (x, 4), (x, 10), 2)
    elif block == CAVE_MOSS:
        # Opaque pixel clusters on a transparent canvas: moss clings to a wall
        # instead of appearing as a full floating stone tile.
        for x, y, w, h, col in (
            (1, 9, 5, 3, (31, 68, 45)), (3, 7, 5, 3, (43, 91, 54)),
            (7, 9, 4, 3, (35, 79, 48)), (10, 7, 4, 3, (48, 103, 58)),
            (5, 12, 5, 2, (27, 61, 42)), (11, 11, 3, 2, (32, 72, 45)),
        ):
            rect(x, y, w, h, col)
        for x, y in ((2, 8), (4, 6), (7, 8), (10, 6), (13, 9), (6, 11), (9, 12)):
            px(x, y, (105, 157, 83))
        for x, y in ((3, 10), (8, 10), (12, 8)):
            px(x, y, (143, 184, 103))
    elif block == GLOW_CRYSTAL:
        # Faceted crystal shards with dark mineral outlines; no opaque square
        # background, so the cave wall remains visible around the cluster.
        pygame.draw.polygon(tex16, (22, 54, 73), [(2, 15), (4, 6), (7, 1), (9, 7), (8, 15)])
        pygame.draw.polygon(tex16, (38, 119, 145), [(4, 14), (5, 6), (7, 2), (7, 13)])
        pygame.draw.polygon(tex16, (133, 226, 226), [(5, 7), (7, 2), (7, 10), (6, 12)])
        pygame.draw.polygon(tex16, (26, 73, 104), [(8, 15), (10, 7), (13, 3), (15, 13), (12, 15)])
        pygame.draw.polygon(tex16, (64, 166, 190), [(10, 13), (11, 7), (13, 4), (13, 12)])
        for x, y in ((6, 4), (11, 7), (13, 5)):
            px(x, y, (224, 255, 251))
    elif block == STALACTITE:
        # A hanging calcite tooth attached at the top edge.
        pygame.draw.polygon(tex16, (52, 55, 62), [(2, 0), (14, 0), (12, 4), (10, 7), (9, 12), (7, 15), (6, 10), (4, 6)])
        pygame.draw.polygon(tex16, (119, 123, 133), [(3, 0), (8, 0), (7, 8), (6, 11), (4, 5)])
        pygame.draw.line(tex16, (177, 181, 188), (4, 1), (6, 6), 1)
        px(8, 13, (42, 45, 53))
    elif block == STALAGMITE:
        # Matching floor tooth, grounded at the bottom edge.
        pygame.draw.polygon(tex16, (52, 55, 62), [(1, 15), (5, 7), (7, 2), (9, 6), (11, 10), (15, 15)])
        pygame.draw.polygon(tex16, (119, 123, 133), [(2, 15), (6, 7), (7, 3), (8, 12), (8, 15)])
        pygame.draw.line(tex16, (177, 181, 188), (7, 5), (10, 12), 1)
    elif block == KELP:
        for x, y, w, h in ((7, 3, 2, 13), (4, 7, 2, 7), (10, 5, 2, 9)):
            rect(x, y, w, h, (31, 105, 72)); px(x, y, (91, 174, 112))
        for x, y in ((5, 8), (11, 6), (8, 4), (6, 11), (11, 10)):
            px(x, y, (123, 194, 126))
    elif block == CORAL:
        rect(6, 10, 4, 5, (174, 72, 91))
        for x, y, w, h in ((3, 5, 3, 6), (6, 2, 3, 9), (9, 5, 3, 6), (12, 8, 2, 4)):
            rect(x, y, w, h, (220, 103, 117)); px(x, y, (255, 190, 150))
        for x, y in ((4, 4), (7, 1), (10, 4), (13, 7)):
            px(x, y, (255, 211, 167))
    elif block == OCEAN_FISH:
        rect(3, 6, 9, 5, (236, 151, 76)); rect(5, 5, 5, 1, (255, 205, 118))
        px(13, 7, (236, 151, 76)); px(13, 8, (236, 151, 76)); px(13, 9, (236, 151, 76))
        px(5, 7, (255, 238, 194)); px(4, 7, (35, 45, 55))
    elif block == SUGAR_CANE:
        # Seamless stacked reed: continuous central stalk, subtle side shading,
        # and only a midpoint node (never a cap at the tile boundary).
        rect(6, 0, 4, 16, (72, 126, 54))
        rect(7, 0, 2, 16, (139, 184, 82))
        rect(7, 0, 1, 16, (190, 218, 130))
        rect(6, 8, 4, 1, (65, 113, 49))
        px(7, 7, (168, 203, 112)); px(8, 9, (183, 211, 126))
        # Tiny leaf collars sit within the segment so the stalk still joins cleanly.
        px(5, 4, (91, 151, 67)); px(10, 12, (87, 145, 64))
    elif block == TORCH:
        rect(7, 6, 2, 10, PAL["oak_mid"])
        px(7, 6, PAL["oak_hi"])
        rect(7, 4, 2, 2, (255, 168, 38))
        rect(7, 2, 2, 2, (255, 240, 130))
        px(7, 2, (255, 252, 210))
    elif block == LANTERN:
        rect(7, 1, 2, 3, PAL["stone_mid"])
        rect(5, 4, 6, 2, PAL["stone_dark"])
        rect(5, 6, 6, 7, (244, 192, 66))
        rect(6, 7, 4, 5, (255, 238, 140))
        px(7, 8, (255, 252, 220))
        rect(5, 13, 6, 2, PAL["stone_dark"])
    elif block in SAPLING_BLOCKS:
        if block == BIRCH_SAPLING:
            rim, mid, dark = PAL["birch_leaf_rim"], PAL["birch_leaf_mid"], PAL["birch_leaf_dark"]
            bark_hi, bark_lo = PAL["birch_white"], PAL["birch_mark"]
        elif block == SPRUCE_SAPLING:
            rim, mid, dark = PAL["spruce_leaf_rim"], PAL["spruce_leaf_mid"], PAL["spruce_leaf_dark"]
            bark_hi, bark_lo = PAL["spruce_hi"], PAL["spruce_dark"]
        else:
            rim, mid, dark = PAL["leaf_rim"], PAL["leaf_mid"], PAL["leaf_dark"]
            bark_hi, bark_lo = PAL["oak_hi"], PAL["oak_dark"]
        rect(7, 9, 2, 7, bark_lo)
        px(7, 9, bark_hi)
        for lx, ly, c in [
            (6, 4, mid), (7, 3, rim), (8, 3, rim), (9, 4, mid),
            (5, 6, dark), (6, 6, rim), (7, 5, rim), (8, 5, mid),
            (9, 6, rim), (10, 6, dark), (6, 8, dark), (9, 8, dark),
        ]:
            px(lx, ly, c)
    elif block == CACTUS:
        rect(3, 0, 10, 16, PAL["grass_edge"])
        rect(3, 0, 2, 16, PAL["grass_shadow"])
        rect(11, 0, 2, 16, PAL["grass_shadow"])
        rect(5, 0, 2, 16, PAL["grass_top"])
        for sx, sy in [(2, 3), (13, 5), (2, 9), (13, 12), (8, 2), (7, 8)]:
            px(sx, sy, (242, 246, 236))
    elif block == TALL_GRASS:
        blades = [(2, 10, 6), (5, 8, 8), (8, 9, 7), (11, 8, 8), (13, 11, 5)]
        for bx, by, bh in blades:
            for i in range(bh):
                c = PAL["grass_top_hi"] if i < 2 else (PAL["grass_top"] if i < 4 else PAL["grass_edge"])
                px(bx + (1 if i < 2 else 0), by + i, c)
    elif block == FLOWER:
        rect(7, 8, 2, 8, PAL["grass_edge"])
        px(6, 11, PAL["grass_top"])
        px(9, 10, PAL["grass_top"])
        rect(6, 4, 4, 4, PAL["flower_red"])
        px(6, 4, (244, 96, 96))
        rect(7, 5, 2, 2, PAL["flower_yellow"])
    elif block == WHEAT_CROP:
        for sx in (3, 6, 9, 12):
            rect(sx, 7, 1, 9, (176, 148, 42))
            rect(sx, 4, 2, 3, (236, 210, 72))
            px(sx, 4, (248, 226, 104))
    elif block == CARROT_CROP:
        for cx in (4, 8, 12):
            rect(cx - 1, 8, 3, 3, PAL["grass_top"])
            px(cx, 8, PAL["grass_top_hi"])
            rect(cx, 11, 2, 5, (236, 132, 34))
            px(cx, 11, (248, 158, 62))
    elif block == SNOW_LAYER:
        rect(0, 12, 16, 4, PAL["snow_mid"])
        rect(0, 12, 16, 1, PAL["snow_hi"])
        rect(0, 15, 16, 1, PAL["snow_dark"])
    elif block == FENCE:
        rect(6, 1, 4, 15, PAL["plank_mid"])
        rect(6, 1, 1, 15, PAL["plank_hi"])
        rect(9, 1, 1, 15, PAL["plank_dark"])
        rect(0, 4, 16, 3, PAL["plank_mid"])
        rect(0, 4, 16, 1, PAL["plank_hi"])
        rect(0, 10, 16, 3, PAL["plank_mid"])
        rect(0, 10, 16, 1, PAL["plank_hi"])
    elif block == DOOR_CLOSED:
        rect(2, 0, 12, 16, PAL["plank_dark"])
        rect(3, 1, 10, 14, PAL["plank_mid"])
        rect(5, 2, 6, 5, PAL["plank_dark"])
        rect(6, 3, 4, 3, PAL["plank_hi"])
        rect(5, 9, 6, 5, PAL["plank_dark"])
        rect(6, 10, 4, 3, PAL["plank_hi"])
        rect(11, 7, 2, 2, PAL["gold"])
    elif block == DOOR_OPEN:
        rect(1, 0, 3, 16, PAL["plank_mid"])
        rect(2, 0, 1, 16, PAL["plank_hi"])
        rect(3, 0, 1, 16, PAL["plank_dark"])
    elif block == LADDER:
        # Chunky, evenly spaced ladder rails and inset rungs with clear shading.
        rect(1, 0, 4, 16, PAL["plank_dark"]); rect(2, 0, 2, 16, PAL["plank_mid"]); rect(2, 0, 1, 16, PAL["plank_hi"])
        rect(11, 0, 4, 16, PAL["plank_dark"]); rect(12, 0, 2, 16, PAL["plank_mid"]); rect(12, 0, 1, 16, PAL["plank_hi"])
        for ry in (2, 6, 10, 14):
            rect(4, ry, 8, 3, PAL["plank_dark"])
            rect(4, ry, 8, 2, PAL["plank_mid"])
            rect(4, ry, 7, 1, PAL["plank_hi"])
            px(4, ry+2, PAL["plank_dark"]); px(11, ry+2, PAL["plank_dark"])

    elif block == FERN:
        # Layered, sharply stepped fronds with central veins and alternating tips.
        pygame.draw.line(tex16, (42, 83, 43), (8, 15), (8, 3), 2)
        pygame.draw.line(tex16, (104, 158, 72), (8, 13), (8, 5), 1)
        for yy, left, right in ((13, 3, 6), (11, 2, 7), (9, 3, 9), (7, 5, 11), (5, 7, 13)):
            pygame.draw.polygon(tex16, (37, 91, 48), [(8, yy), (left-1, yy-3), (left+2, yy-2), (8, yy+1)])
            pygame.draw.polygon(tex16, (62, 137, 61), [(8, yy), (right+2, yy-3), (right, yy-1), (8, yy+1)])
            px(left, yy-2, (145, 188, 91)); px(right+1, yy-2, (145, 188, 91))
        px(7, 2, (125, 176, 86)); px(8, 1, (164, 199, 111))
    elif block == BUSH:
        # Dense layered shrub with a dark silhouette, bright leaf clusters and berries.
        pygame.draw.rect(tex16, (61, 48, 34), (6, 12, 4, 4))
        pygame.draw.polygon(tex16, (28, 70, 38), [(1, 13), (2, 7), (5, 5), (6, 2), (10, 3), (13, 6), (15, 12), (13, 15), (3, 15)])
        pygame.draw.polygon(tex16, (48, 111, 51), [(2, 11), (4, 6), (7, 4), (10, 5), (14, 9), (12, 13), (5, 14)])
        for bx, by, col in ((4, 8, (107, 166, 71)), (7, 6, (125, 181, 77)), (11, 9, (95, 151, 63)), (6, 11, (88, 145, 58)), (12, 6, (136, 185, 83))):
            px(bx, by, col); px(bx+1, by, col)
        for bx, by in ((4, 12), (10, 10)):
            px(bx, by, (177, 51, 54)); px(bx+1, by, (224, 89, 70))
    elif block == MUSHROOM:
        # Stem, gills, broad cap and bright pixel highlights.
        pygame.draw.rect(tex16, (91, 72, 58), (6, 9, 5, 7))
        pygame.draw.rect(tex16, (229, 214, 181), (7, 8, 3, 7))
        pygame.draw.rect(tex16, (157, 128, 94), (7, 13, 3, 2))
        pygame.draw.polygon(tex16, (112, 42, 39), [(1, 8), (3, 3), (7, 1), (12, 2), (15, 7), (13, 10), (3, 10)])
        pygame.draw.polygon(tex16, (190, 62, 54), [(3, 7), (5, 3), (9, 2), (13, 5), (13, 8), (4, 8)])
        for mx, my in ((5, 4), (9, 3), (12, 6), (7, 7)):
            px(mx, my, (248, 230, 199)); px(mx+1, my, (248, 230, 199))
    elif block == SHELF_MUSHROOM:
        # Bracket fungus with layered cap, pale underside and ringed growth edge.
        pygame.draw.rect(tex16, (56, 39, 29), (0, 6, 5, 10))
        pygame.draw.rect(tex16, (119, 76, 53), (2, 7, 4, 8))
        pygame.draw.polygon(tex16, (54, 35, 29), [(1, 8), (3, 5), (7, 3), (13, 3), (15, 6), (14, 9), (10, 10), (3, 10)])
        pygame.draw.polygon(tex16, (139, 72, 54), [(2, 7), (5, 4), (11, 4), (14, 6), (12, 8), (4, 8)])
        pygame.draw.polygon(tex16, (196, 144, 108), [(4, 8), (9, 8), (13, 7), (12, 10), (5, 10)])
        pygame.draw.line(tex16, (244, 216, 184), (5, 5), (12, 5), 1)
        pygame.draw.line(tex16, (91, 56, 43), (3, 10), (12, 10), 1)
        px(5, 6, (219, 156, 116)); px(12, 6, (215, 148, 108))
    elif block == BEE_NEST:
        # Golden striped hive with a deep entrance and small wax highlights.
        pygame.draw.rect(tex16, (66, 43, 27), (2, 1, 13, 15))
        pygame.draw.rect(tex16, (177, 119, 44), (3, 2, 11, 13))
        pygame.draw.rect(tex16, (224, 174, 73), (4, 3, 9, 2))
        pygame.draw.rect(tex16, (126, 78, 34), (3, 6, 11, 2))
        pygame.draw.rect(tex16, (227, 174, 70), (3, 8, 11, 2))
        pygame.draw.rect(tex16, (133, 83, 36), (3, 11, 11, 2))
        pygame.draw.ellipse(tex16, (37, 28, 23), (7, 10, 5, 5))
        pygame.draw.ellipse(tex16, (12, 12, 14), (8, 11, 3, 3))
        px(5, 4, (250, 218, 132)); px(6, 4, (250, 218, 132))
    elif block == FALLEN_LOG:
        # Broken log with layered bark, moss and a readable cut end grain.
        pygame.draw.polygon(tex16, (43, 29, 22), [(0, 5), (3, 3), (11, 3), (15, 6), (15, 12), (12, 14), (0, 12)])
        pygame.draw.polygon(tex16, (111, 70, 40), [(0, 6), (4, 5), (11, 5), (14, 8), (13, 12), (1, 11)])
        pygame.draw.line(tex16, (169, 119, 68), (1, 6), (11, 6), 2)
        pygame.draw.line(tex16, (73, 47, 29), (2, 10), (10, 10), 1)
        pygame.draw.circle(tex16, (50, 32, 23), (13, 8), 4)
        pygame.draw.circle(tex16, (208, 160, 104), (13, 8), 3)
        pygame.draw.circle(tex16, (135, 88, 51), (13, 8), 2, 1)
        pygame.draw.circle(tex16, (239, 199, 139), (13, 8), 1)
        for mx, my in ((3, 4), (6, 4), (8, 5)):
            px(mx, my, (91, 137, 62))
    elif block == BLUE_FLOWER:
        pygame.draw.line(tex16, (48, 112, 55), (8, 15), (8, 7), 1)
        pygame.draw.line(tex16, (62, 142, 66), (8, 12), (5, 10), 1)
        for fx, fy in ((8, 3), (5, 5), (8, 7), (11, 5), (6, 2), (10, 2)):
            pygame.draw.rect(tex16, (56, 105, 207), (fx, fy, 3, 3))
        pygame.draw.rect(tex16, (255, 225, 91), (8, 4, 2, 2))

    if block != SUGAR_CANE:
        _apply_16x16_dark_outline(tex16)


def _paint_16x16_beta_block(block: int, tex16: pygame.Surface) -> None:
    rng = random.Random(42 + block * 13)
    base_col = BLOCKS.get(block, {"color": PAL["stone_mid"]})["color"]
    clusters = [(2, 3), (8, 2), (11, 6), (4, 9), (9, 11), (2, 13), (12, 12)]

    if block == BED:
        # Crisp side-profile miniature 2-block bed icon for inventory/hotbar
        tex16.fill((0, 0, 0, 0)) if tex16.get_flags() & pygame.SRCALPHA else tex16.fill((58, 42, 32))
        pygame.draw.rect(tex16, (108, 70, 40), (1, 5, 2, 10))
        pygame.draw.rect(tex16, (108, 70, 40), (13, 7, 2, 8))
        pygame.draw.rect(tex16, (148, 98, 56), (1, 10, 14, 3))
        pygame.draw.rect(tex16, (244, 236, 220), (3, 6, 4, 4))
        pygame.draw.rect(tex16, (216, 204, 184), (3, 9, 4, 1))
        pygame.draw.rect(tex16, (196, 56, 62), (7, 6, 6, 4))
        pygame.draw.rect(tex16, (226, 86, 88), (7, 6, 6, 2))
        pygame.draw.rect(tex16, (142, 34, 40), (7, 9, 6, 1))
    elif block == CAVE_FLOOR:
        # Mossy cave stone: irregular, chunky rock plates with deep seams and
        # tiny damp moss colonies. The surface stays predominantly stone.
        tex16.fill((38, 44, 43))
        plates = (
            (0, 1, 6, 5, (77, 83, 80)), (7, 0, 8, 4, (65, 73, 72)),
            (8, 5, 7, 4, (83, 86, 79)), (0, 7, 5, 5, (61, 69, 67)),
            (6, 10, 5, 5, (73, 78, 72)), (12, 10, 4, 5, (57, 65, 63)),
            (2, 13, 3, 3, (86, 87, 76)), (5, 5, 2, 3, (48, 56, 54)),
        )
        for x, y, w, h, col in plates:
            pygame.draw.rect(tex16, col, (x, y, w, h))
        # Chipped edges and mineral flecks break up repeated tile silhouettes.
        for a, b, c, d in ((0, 6, 5, 6), (6, 0, 6, 4), (8, 4, 15, 4),
                           (5, 9, 10, 9), (11, 9, 15, 9), (1, 12, 5, 12), (11, 15, 15, 15)):
            pygame.draw.line(tex16, (31, 37, 37), (a, b), (c, d), 1)
        for x, y, col in ((2, 3, (119, 123, 110)), (4, 10, (102, 112, 103)),
                          (12, 2, (107, 116, 111)), (14, 12, (122, 120, 101)),
                          (8, 12, (98, 107, 99)), (1, 14, (102, 108, 98)),
                          (10, 6, (111, 116, 103))):
            tex16.set_at((x, y), col)
        # Moss grows in broken crevices, never as a broad green overlay.
        for x, y, w in ((1, 1, 3), (9, 4, 3), (2, 11, 3), (11, 14, 3), (6, 8, 2)):
            pygame.draw.line(tex16, (34, 68, 47), (x, y), (x + w - 1, y), 2)
            pygame.draw.line(tex16, (75, 119, 69), (x, y), (x + max(1, w - 2), y), 1)
        for x, y in ((2, 1), (10, 4), (3, 11), (12, 14)):
            tex16.set_at((x, y), (111, 148, 83))
    elif block == CAVE_MOSS:
        # Opaque cave-rock tile with damp moss integrated into its surface.
        tex16.fill((66, 72, 67))
        for sx,sy,sw,sh,col in ((1,2,5,4,(78,82,75)),(8,1,7,5,(54,62,59)),(2,8,6,5,(57,65,59)),(10,9,5,6,(78,80,68))):
            pygame.draw.rect(tex16,col,(sx,sy,sw,sh))
        for mx, my, mw in ((1, 11, 5), (5, 9, 6), (10, 11, 5), (4, 13, 8)):
            pygame.draw.ellipse(tex16, (35, 77, 54), (mx, my, mw, 3))
            pygame.draw.line(tex16, (83, 151, 91), (mx + 1, my), (mx + mw - 2, my), 1)
        for mx, my in ((3, 8), (7, 7), (12, 9)):
            pygame.draw.line(tex16, (103, 176, 105), (mx, my + 4), (mx - 1, my), 1)
    elif block == GLOW_CRYSTAL:
        # Solid dark stone backing prevents transparent cutout halos in cave walls.
        tex16.fill((48, 57, 64))
        for sx,sy,sw,sh in ((1,2,5,4),(9,1,6,5),(2,10,5,5),(10,10,5,5)):
            pygame.draw.rect(tex16,(62,70,74),(sx,sy,sw,sh))
        # Faceted cyan/lilac mineral cluster; the actual glow is drawn by the light pass.
        pygame.draw.polygon(tex16, (25, 83, 108), [(2, 14), (4, 5), (7, 1), (9, 7), (8, 15)])
        pygame.draw.polygon(tex16, (66, 185, 205), [(4, 13), (5, 5), (7, 2), (7, 13)])
        pygame.draw.polygon(tex16, (160, 250, 247), [(5, 5), (7, 2), (7, 10), (6, 12)])
        pygame.draw.polygon(tex16, (42, 112, 151), [(8, 14), (10, 7), (12, 4), (14, 12), (12, 15)])
        pygame.draw.line(tex16, (224, 255, 255), (6, 4), (7, 2), 1)
        pygame.draw.line(tex16, (128, 230, 244), (11, 7), (12, 5), 1)
    elif block == STALACTITE:
        # Opaque cave-stone backing; spike is carved into the tile rather than alpha-cut.
        tex16.fill((65, 67, 72))
        for sx,sy in ((2,3),(11,2),(5,12),(13,13)):
            tex16.set_at((sx,sy),(82,84,88))
        pygame.draw.polygon(tex16, (58, 59, 69), [(2, 0), (14, 0), (12, 5), (9, 11), (8, 15), (6, 10), (4, 5)])
        pygame.draw.polygon(tex16, (139, 140, 150), [(3, 1), (8, 1), (7, 9), (6, 11), (4, 5)])
        pygame.draw.line(tex16, (181, 182, 190), (4, 2), (6, 6), 1)
    elif block == STALAGMITE:
        tex16.fill((65, 67, 72))
        for sx,sy in ((2,3),(11,2),(5,12),(13,13)):
            tex16.set_at((sx,sy),(82,84,88))
        pygame.draw.polygon(tex16, (58, 59, 69), [(2, 15), (6, 5), (8, 1), (10, 6), (14, 15)])
        pygame.draw.polygon(tex16, (139, 140, 150), [(3, 15), (7, 5), (8, 2), (8, 13)])
        pygame.draw.line(tex16, (181, 182, 190), (8, 4), (11, 12), 1)
    elif block == WOOD_WALL:
        # Warm Terraria-style background timber wall (recessed darker tone than solid planks)
        w_hi, w_mid, w_lo, w_seam = (146, 110, 68), (118, 86, 50), (92, 64, 36), (62, 42, 24)
        tex16.fill(w_mid)
        for py_row in (0, 4, 8, 12):
            pygame.draw.line(tex16, w_hi, (0, py_row + 1), (15, py_row + 1))
            pygame.draw.line(tex16, w_lo, (0, py_row + 3), (15, py_row + 3))
            pygame.draw.line(tex16, w_seam, (0, py_row), (15, py_row))
        for vx, vy0, vy1 in ((5, 1, 3), (11, 5, 7), (3, 9, 11), (10, 13, 15)):
            pygame.draw.line(tex16, w_seam, (vx, vy0), (vx, vy1))
    elif block == STONE_WALL:
        # Recessed Terraria-style masonry stone wall
        s_hi, s_mid, s_lo, s_seam = (102, 102, 110), (78, 78, 86), (60, 60, 68), (42, 42, 48)
        tex16.fill(s_mid)
        for py_row in (0, 5, 10):
            pygame.draw.line(tex16, s_seam, (0, py_row), (15, py_row))
            pygame.draw.line(tex16, s_hi, (0, py_row + 1), (15, py_row + 1))
        for vx, vy0, vy1 in ((7, 1, 4), (3, 6, 9), (12, 6, 9), (8, 11, 15)):
            pygame.draw.line(tex16, s_seam, (vx, vy0), (vx, vy1))
        for dx, dy in ((2, 3), (10, 2), (6, 8), (13, 13), (3, 13)):
            tex16.set_at((dx, dy), s_lo)
    elif block == TOMBSTONE:
        tex16.fill((80, 84, 94))
        pygame.draw.rect(tex16, (145, 151, 163), (3, 2, 10, 13))
        pygame.draw.rect(tex16, (70, 74, 84), (1, 14, 14, 2))
        pygame.draw.line(tex16, (72, 76, 87), (8, 5), (8, 12), 1)
        pygame.draw.line(tex16, (72, 76, 87), (6, 7), (10, 7), 1)
    elif block == WOOD:
        tex16.fill(PAL["oak_mid"])
        for x in range(16):
            if x in (0, 1, 14, 15):
                pygame.draw.line(tex16, PAL["oak_dark"], (x, 0), (x, 15))
        for mx, my, mw in [(3, 3, 5), (8, 7, 5), (4, 11, 5)]:
            pygame.draw.line(tex16, PAL["oak_hi"], (mx, my), (mx + mw, my))
            pygame.draw.line(tex16, PAL["oak_dark"], (mx, my + 1), (mx + mw, my + 1))

    elif block == BIRCH_WOOD:
        tex16.fill(PAL["birch_white"])
        for x in (13, 14, 15):
            pygame.draw.line(tex16, PAL["birch_shade"], (x, 0), (x, 15))
        for mx, my, mw in [(2, 3, 4), (8, 6, 5), (3, 11, 4), (9, 13, 3)]:
            pygame.draw.line(tex16, PAL["birch_mark"], (mx, my), (mx + mw, my))

    elif block == SPRUCE_WOOD:
        tex16.fill(PAL["spruce_mid"])
        for x in range(16):
            if x in (0, 14, 15):
                pygame.draw.line(tex16, PAL["spruce_dark"], (x, 0), (x, 15))
            elif x == 1:
                pygame.draw.line(tex16, PAL["spruce_hi"], (x, 0), (x, 15))
        for mx, my, mw in [(3, 2, 5), (7, 6, 5), (4, 10, 6), (6, 13, 5)]:
            pygame.draw.line(tex16, PAL["spruce_hi"], (mx, my), (mx + mw, my))
            pygame.draw.line(tex16, PAL["spruce_dark"], (mx, my + 1), (mx + mw, my + 1))

    elif block in (GRASS, DIRT, FARMLAND):
        tex16.fill(PAL["dirt_base"])
        for cx, cy in clusters:
            if block != GRASS or cy >= 5:
                tex16.set_at((cx, cy), PAL["dirt_speck_hi"])
                if cx + 1 < 16:
                    tex16.set_at((cx + 1, cy), PAL["dirt_speck_mid"])
                if cy + 1 < 16:
                    tex16.set_at((cx, cy + 1), PAL["dirt_dark"])
        for _ in range(22):
            px_x = rng.randint(0, 15)
            px_y = rng.randint(4 if block == GRASS else 0, 15)
            tex16.set_at((px_x, px_y), rng.choice([PAL["dirt_speck_hi"], PAL["dirt_speck_mid"], PAL["dirt_dark"]]))

        if block == GRASS:
            overhang = [3, 4, 3, 2, 4, 4, 3, 2, 3, 4, 3, 2, 4, 3, 2, 3]
            for x in range(16):
                h = overhang[x]
                tex16.set_at((x, 0), PAL["grass_top_hi"])
                for y in range(1, h):
                    tex16.set_at((x, y), PAL["grass_top"] if y < h - 1 else PAL["grass_edge"])
                tex16.set_at((x, h), PAL["grass_shadow"])
        elif block == FARMLAND:
            for y in range(16):
                for x in range(16):
                    tex16.set_at((x, y), PAL["dirt_deep"] if y % 4 in (0, 1) else PAL["dirt_base"])

    elif block in (STONE, COAL, IRON_ORE, GOLD_ORE, DIAMOND_ORE, COBBLESTONE, FURNACE):
        tex16.fill(PAL["stone_mid"])
        for gx, gy in [(2, 3), (7, 2), (12, 4), (4, 8), (10, 7), (2, 13), (8, 12), (13, 13)]:
            tex16.set_at((gx, gy), PAL["stone_dark"])
            if gx + 1 < 16:
                tex16.set_at((gx + 1, gy), PAL["stone_hi"])
        for _ in range(16):
            sx, sy = rng.randint(0, 15), rng.randint(0, 15)
            tex16.set_at((sx, sy), rng.choice([PAL["stone_hi"], PAL["stone_dark"]]))

        if block == COBBLESTONE:
            # Rough, rounded cobble faces separated by dark irregular mortar.
            tex16.fill((58, 59, 64))
            stones = [
                [(1, 1), (6, 0), (8, 2), (7, 5), (2, 6), (0, 4)],
                [(9, 0), (14, 1), (15, 4), (13, 6), (9, 5), (8, 2)],
                [(2, 7), (6, 6), (8, 8), (7, 12), (3, 13), (1, 10)],
                [(9, 7), (13, 6), (15, 9), (14, 13), (10, 14), (8, 11)],
                [(0, 13), (3, 12), (6, 14), (7, 15), (0, 15)],
            ]
            shades = [(116, 117, 122), (104, 105, 111), (126, 127, 132), (94, 95, 101), (111, 112, 117)]
            for idx, pts in enumerate(stones):
                # Some cobble polygons intentionally have five vertices while
                # others have six. Shade their edges cyclically instead of
                # assuming every polygon contains pts[5] (which crashed when
                # Creative mode rendered the COBBLESTONE icon).
                pygame.draw.polygon(tex16, shades[idx % len(shades)], pts)
                edge_count = len(pts)
                if edge_count >= 3:
                    pygame.draw.line(tex16, (157, 158, 162), pts[0], pts[1], 1)
                    pygame.draw.line(tex16, (139, 140, 145), pts[1], pts[2], 1)
                    pygame.draw.line(tex16, (73, 74, 80), pts[edge_count // 2], pts[(edge_count // 2 + 1) % edge_count], 1)
                    pygame.draw.line(tex16, (80, 81, 87), pts[-1], pts[0], 1)
                # Tiny chips and pits keep the texture from reading as brick.
                px, py = pts[2]
                tex16.set_at((max(0, min(15, px - 1)), max(0, min(15, py + 1))), (82, 83, 89))
            for px, py in ((4, 3), (12, 3), (4, 9), (12, 10), (2, 14), (9, 14)):
                tex16.set_at((px, py), (67, 68, 74))
        elif block in (COAL, IRON_ORE, GOLD_ORE, DIAMOND_ORE):
            col_key = {COAL: "coal", IRON_ORE: "iron", GOLD_ORE: "gold", DIAMOND_ORE: "diamond"}[block]
            ore_c = PAL[col_key]
            spots = [(3, 4), (4, 4), (4, 5), (10, 3), (11, 4), (7, 8), (8, 8), (7, 9), (4, 11), (11, 11), (12, 11)]
            for ox, oy in spots:
                tex16.set_at((ox, oy), PAL["stone_seam"])
                if ox + 1 < 16:
                    tex16.set_at((ox + 1, oy), ore_c)
            if block in (GOLD_ORE, DIAMOND_ORE):
                tex16.set_at((4, 4), (255, 255, 255))
                tex16.set_at((8, 8), (255, 255, 255))
        elif block == FURNACE:
            pygame.draw.rect(tex16, PAL["stone_seam"], (4, 5, 8, 8))
            pygame.draw.rect(tex16, PAL["stone_hi"], (5, 6, 6, 6), 1)
            pygame.draw.rect(tex16, (20, 18, 22), (6, 7, 4, 5))

    elif block in PLANK_BLOCKS:
        if block == BIRCH_PLANKS:
            p_hi, p_mid, p_dark = PAL["birch_plank_hi"], PAL["birch_plank_mid"], PAL["birch_plank_dark"]
        elif block == SPRUCE_PLANKS:
            p_hi, p_mid, p_dark = PAL["spruce_plank_hi"], PAL["spruce_plank_mid"], PAL["spruce_plank_dark"]
        else:
            p_hi, p_mid, p_dark = PAL["plank_hi"], PAL["plank_mid"], PAL["plank_dark"]
        tex16.fill(p_mid)
        pygame.draw.rect(tex16, p_hi, (0, 1, 16, 6))
        pygame.draw.rect(tex16, p_hi, (0, 9, 16, 6))
        pygame.draw.line(tex16, p_dark, (0, 7), (15, 7))
        pygame.draw.line(tex16, p_dark, (0, 15), (15, 15))
        pygame.draw.line(tex16, p_dark, (6, 1), (6, 6))
        pygame.draw.line(tex16, p_dark, (12, 9), (12, 14))

    elif block == CRAFTING_TABLE:
        # A more recognizable workbench: framed 3x3 grid on top, tool marks on apron.
        oak_hi, oak_mid, oak_dark = PAL["plank_hi"], PAL["plank_mid"], PAL["plank_dark"]
        tex16.fill(oak_mid)
        pygame.draw.rect(tex16, (76, 49, 30), (0, 0, 16, 16))
        pygame.draw.rect(tex16, oak_hi, (1, 1, 14, 14))
        pygame.draw.rect(tex16, (112, 77, 43), (2, 2, 12, 12))
        pygame.draw.rect(tex16, (226, 194, 137), (3, 3, 10, 10))
        for gy in (4, 7, 10):
            for gx in (4, 7, 10):
                pygame.draw.rect(tex16, (150, 111, 67), (gx, gy, 2, 2))
                tex16.set_at((gx, gy), (247, 226, 183))
        pygame.draw.rect(tex16, oak_dark, (1, 13, 14, 2))
        pygame.draw.line(tex16, (230, 197, 139), (3, 14), (6, 12))
        pygame.draw.line(tex16, (230, 197, 139), (8, 12), (11, 14))
        pygame.draw.line(tex16, (65, 43, 28), (13, 12), (13, 14))

    elif block == CHEST:
        tex16.fill(PAL["plank_mid"])
        pygame.draw.rect(tex16, PAL["plank_hi"], (1, 1, 14, 5))
        pygame.draw.line(tex16, PAL["plank_dark"], (1, 7), (14, 7))
        pygame.draw.rect(tex16, PAL["plank_dark"], (6, 6, 4, 4))
        pygame.draw.rect(tex16, PAL["gold"], (7, 7, 2, 2))

    elif block in LEAVES_BLOCKS:
        if block == BIRCH_LEAVES:
            l_rim, l_mid, l_dark, l_deep = PAL["birch_leaf_rim"], PAL["birch_leaf_mid"], PAL["birch_leaf_dark"], PAL["leaf_dark"]
        elif block == SPRUCE_LEAVES:
            l_rim, l_mid, l_dark, l_deep = PAL["spruce_leaf_rim"], PAL["spruce_leaf_mid"], PAL["spruce_leaf_dark"], PAL["leaf_deep"]
        else:
            l_rim, l_mid, l_dark, l_deep = PAL["leaf_rim"], PAL["leaf_mid"], PAL["leaf_dark"], PAL["leaf_deep"]
        tex16.fill(l_mid)
        for _ in range(38):
            lx, ly = rng.randint(0, 15), rng.randint(0, 15)
            tex16.set_at((lx, ly), rng.choice([l_rim, l_mid, l_dark, l_deep]))

    elif block == SAND:
        tex16.fill(PAL["sand_mid"])
        for cx, cy in clusters:
            tex16.set_at((cx, cy), PAL["sand_hi"])
            if cx + 1 < 16:
                tex16.set_at((cx + 1, cy), PAL["sand_dark"])
        for _ in range(14):
            tex16.set_at((rng.randint(0, 15), rng.randint(0, 15)), rng.choice([PAL["sand_hi"], PAL["sand_dark"]]))

    elif block == SANDSTONE:
        tex16.fill(PAL["sand_mid"])
        pygame.draw.rect(tex16, PAL["sand_hi"], (0, 1, 16, 3))
        pygame.draw.line(tex16, PAL["sand_dark"], (0, 7), (15, 7))
        pygame.draw.line(tex16, PAL["sand_dark"], (0, 12), (15, 12))

    elif block == SNOW_BLOCK:
        tex16.fill(PAL["snow_mid"])
        for cx, cy in [(3, 4), (9, 3), (6, 10), (12, 11)]:
            tex16.set_at((cx, cy), PAL["snow_dark"])
            if cx + 1 < 16:
                tex16.set_at((cx + 1, cy), PAL["snow_hi"])
        for _ in range(12):
            tex16.set_at((rng.randint(0, 15), rng.randint(0, 15)), rng.choice([PAL["snow_hi"], PAL["snow_dark"]]))

    elif block == STONE_BRICK:
        tex16.fill(PAL["stone_mid"])
        for y_line in (5, 10):
            pygame.draw.line(tex16, PAL["stone_seam"], (0, y_line), (15, y_line))
        pygame.draw.line(tex16, PAL["stone_seam"], (8, 0), (8, 4))
        pygame.draw.line(tex16, PAL["stone_seam"], (4, 6), (4, 9))
        pygame.draw.line(tex16, PAL["stone_seam"], (12, 6), (12, 9))
        pygame.draw.line(tex16, PAL["stone_seam"], (8, 11), (8, 15))
        for by_top in (1, 6, 11):
            pygame.draw.line(tex16, PAL["stone_hi"], (0, by_top), (15, by_top))

    elif block == GLASS:
        tex16.fill((198, 230, 244))
        for dx, dy in [(2, 3), (3, 2), (4, 2), (11, 12), (12, 11)]:
            tex16.set_at((dx, dy), (246, 253, 255))

    else:
        tex16.fill(base_col)


def block_texture(block):
    if block in _BLOCK_TEXTURES:
        return _BLOCK_TEXTURES[block]
    if block == WATER:
        # Every water cell shares the same seamless submerged texture. The
        # exposed waterline is drawn separately by draw_block, never baked into
        # each tile, so stacked cells read as one continuous body of water.
        tex16 = pygame.Surface((16, 16), pygame.SRCALPHA)
        # Flat, low-contrast fill prevents each 32px tile from reading as a
        # separate stacked slab. World-anchored caustics are drawn in draw_block.
        tex16.fill((38, 119, 194, 196))
        tex = pygame.transform.scale(tex16, (TILE, TILE))
        _BLOCK_TEXTURES[block] = tex
        return tex
    if block in CUTOUT_BLOCKS:
        tex16 = pygame.Surface((16, 16), pygame.SRCALPHA)
        _paint_16x16_cutout_block(block, tex16)
    else:
        tex16 = pygame.Surface((16, 16)).convert()
        _paint_16x16_beta_block(block, tex16)
    tex = pygame.transform.scale(tex16, (TILE, TILE))
    _BLOCK_TEXTURES[block] = tex
    return tex


def _get_biome_block_texture(block, biome_name, base_texture):
    if not biome_name or biome_name == "plains":
        return base_texture
    key = (block, biome_name)
    cached = _BIOME_BLOCK_TEXTURES.get(key)
    if cached is not None:
        return cached
    tex = base_texture.copy()
    flora = block in (TALL_GRASS, FLOWER, FERN, BUSH, MUSHROOM, BLUE_FLOWER, SHELF_MUSHROOM, BEE_NEST, FALLEN_LOG, SUGAR_CANE)
    if biome_name == "snow":
        if block == GRASS:
            tex.fill((188, 207, 220), special_flags=pygame.BLEND_RGB_MULT)
            pygame.draw.rect(tex, (236, 246, 251), (0, 0, TILE, max(5, TILE // 7)))
            pygame.draw.line(tex, (255, 255, 255), (0, 2), (TILE, 2), 2)
            for sx, sy in ((4, 8), (17, 6), (29, 10), (43, 7), (55, 9)):
                pygame.draw.rect(tex, (248, 253, 255), (sx, sy, 4, 2))
        elif block in LEAVES_BLOCKS:
            tex.fill((142, 176, 193), special_flags=pygame.BLEND_RGB_MULT)
            for sx, sy in ((3, 3), (15, 7), (28, 2), (42, 13), (53, 5), (21, 25)):
                pygame.draw.rect(tex, (230, 244, 251), (sx, sy, 7, 4))
                pygame.draw.rect(tex, (255, 255, 255), (sx, sy, 4, 2))
        elif flora:
            tex.fill((180, 207, 221), special_flags=pygame.BLEND_RGB_MULT)
            if block in (FERN, BUSH, TALL_GRASS):
                for sx, sy in ((5, 8), (18, 18), (31, 11), (46, 22), (55, 6)):
                    pygame.draw.line(tex, (227, 243, 250), (sx, sy), (sx+3, sy-3), 2)
            elif block in (MUSHROOM, SHELF_MUSHROOM):
                pygame.draw.rect(tex, (245, 250, 253), (5, 4, 26, 5))
                pygame.draw.line(tex, (255, 255, 255), (6, 4), (27, 4), 2)
            elif block == BEE_NEST:
                tex.fill((145, 169, 180), special_flags=pygame.BLEND_RGB_MULT)
                pygame.draw.rect(tex, (225, 239, 246), (10, 7, 27, 5))
            elif block == FALLEN_LOG:
                pygame.draw.line(tex, (228, 239, 243), (2, 4), (TILE-3, 5), 3)
    elif biome_name == "desert":
        if block in LEAVES_BLOCKS or block in (FERN, BUSH, TALL_GRASS):
            tex.fill((194, 177, 126), special_flags=pygame.BLEND_RGB_MULT)
            if block in LEAVES_BLOCKS:
                pygame.draw.rect(tex, (177, 150, 93), (4, 5, 13, 4))
        elif flora:
            tex.fill((219, 190, 145), special_flags=pygame.BLEND_RGB_MULT)
            if block in (MUSHROOM, SHELF_MUSHROOM):
                pygame.draw.rect(tex, (161, 103, 65), (8, 8, 18, 4))
    elif biome_name == "forest":
        if block in LEAVES_BLOCKS or block in (FERN, BUSH, TALL_GRASS):
            tex.fill((226, 245, 218), special_flags=pygame.BLEND_RGB_MULT)
            if block in LEAVES_BLOCKS:
                pygame.draw.rect(tex, (36, 102, 53), (3, 4, 15, 8))
        elif flora:
            tex.fill((233, 247, 223), special_flags=pygame.BLEND_RGB_MULT)
    _BIOME_BLOCK_TEXTURES[key] = tex
    return tex


def _get_exposed_edge_overlay(size: tuple[int, int], exp_t: bool, exp_b: bool, exp_l: bool, exp_r: bool) -> pygame.Surface | None:
    if not (exp_t or exp_b or exp_l or exp_r):
        return None
    key = (size[0], exp_t, exp_b, exp_l, exp_r)
    cached = _EDGE_MASK_CACHE.get(key)
    if cached is not None:
        return cached
    ov = pygame.Surface(size, pygame.SRCALPHA)
    w, h = size
    b_px = max(2, w // 12)
    if exp_t:
        pygame.draw.rect(ov, OUTLINE_COL, (0, 0, w, b_px))
    if exp_b:
        pygame.draw.rect(ov, OUTLINE_COL, (0, h - b_px, w, b_px))
    if exp_l:
        pygame.draw.rect(ov, OUTLINE_COL, (0, 0, b_px, h))
    if exp_r:
        pygame.draw.rect(ov, OUTLINE_COL, (w - b_px, 0, b_px, h))
    _EDGE_MASK_CACHE[key] = ov
    return ov


def _is_same_group(b1: int, b2: int) -> bool:
    if b1 == b2:
        return True
    if b1 in LEAVES_BLOCKS and b2 in LEAVES_BLOCKS:
        return True
    if b1 in (GRASS, DIRT, FARMLAND) and b2 in (GRASS, DIRT, FARMLAND):
        return True
    return False


# ---------------------------------------------------------------------------
# 16x16 Item Sprites with 1px Dark Outlines & Shading
# ---------------------------------------------------------------------------

_ITEM_ICONS: dict[str, pygame.Surface] = {}


def _build_16x16_item_sprite(item: str) -> pygame.Surface:
    s16 = pygame.Surface((16, 16), pygame.SRCALPHA)
    grid: dict[tuple[int, int], tuple[int, int, int]] = {}

    def set_p(x: int, y: int, col: tuple[int, int, int]):
        if 0 <= x < 16 and 0 <= y < 16:
            grid[(x, y)] = col

    def fill_rect(x0: int, y0: int, x1: int, y1: int, col: tuple[int, int, int]):
        for yy in range(y0, y1 + 1):
            for xx in range(x0, x1 + 1):
                set_p(xx, yy, col)

    def bresenham(x0: int, y0: int, x1: int, y1: int, col: tuple[int, int, int]):
        dx = abs(x1 - x0)
        dy = abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        cx, cy = x0, y0
        while True:
            set_p(cx, cy, col)
            if cx == x1 and cy == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                cx += sx
            if e2 < dx:
                err += dx
                cy += sy

    wood_hi, wood_mid, wood_lo = PAL["plank_hi"], PAL["plank_mid"], PAL["plank_dark"]

    def _mat_colors(name: str):
        if "wooden" in name:
            return wood_hi, wood_mid, wood_lo
        if "stone" in name:
            return (162, 162, 170), PAL["stone_mid"], PAL["stone_dark"]
        if "golden" in name or "gold_" in name:
            return (255, 246, 146), (246, 200, 44), (178, 126, 18)
        if "iron" in name:
            return (246, 246, 250), (204, 206, 214), (134, 138, 148)
        if "leather" in name:
            return (198, 130, 74), (154, 92, 46), (104, 58, 26)
        return (170, 252, 255), PAL["diamond"], (36, 158, 178)

    if item == "glow_crystal":
        pygame.draw.polygon(s16, (26, 83, 111), [(2, 13), (5, 3), (8, 1), (10, 8), (8, 14)])
        pygame.draw.polygon(s16, (72, 194, 215), [(4, 12), (6, 4), (8, 2), (8, 12)])
        pygame.draw.polygon(s16, (186, 255, 252), [(6, 4), (8, 2), (8, 9), (7, 11)])
        pygame.draw.polygon(s16, (38, 121, 160), [(8, 14), (11, 6), (13, 4), (15, 13)])
        set_p(7, 3, (255, 255, 255))
        set_p(12, 6, (185, 251, 255))

    elif item == "bow":
        bow_pts = [
            (10, 2), (11, 3), (12, 4), (12, 5), (13, 6), (13, 7),
            (13, 8), (13, 9), (12, 10), (12, 11), (11, 12), (10, 13),
        ]
        for bx, by in bow_pts:
            set_p(bx, by, wood_mid)
            set_p(bx - 1, by, wood_hi if by in (6, 7, 8, 9) else wood_lo)
        bresenham(10, 2, 5, 8, (230, 232, 238))
        bresenham(5, 8, 10, 13, (230, 232, 238))
        set_p(12, 7, (176, 124, 62))
        set_p(12, 8, (176, 124, 62))

    elif item == "arrow":
        bresenham(3, 12, 11, 4, wood_mid)
        bresenham(4, 12, 12, 4, wood_lo)
        # Flint/iron arrowhead
        set_p(11, 3, (224, 230, 238))
        set_p(12, 3, (248, 250, 254))
        set_p(13, 3, (214, 222, 232))
        set_p(12, 4, (174, 182, 194))
        set_p(10, 4, (224, 230, 238))
        set_p(12, 5, (164, 172, 186))
        # White feather fletching
        set_p(2, 11, (248, 248, 252))
        set_p(2, 12, (236, 238, 244))
        set_p(3, 13, (214, 218, 228))
        set_p(4, 13, (244, 244, 248))

    elif item == "feather":
        # Individual white feather with a clear quill, barbs, and cool shadow pixels.
        feather_outline = (112, 112, 116)
        feather_hi = (255, 255, 250)
        feather_mid = (238, 239, 232)
        feather_shadow = (188, 196, 202)
        bresenham(3, 13, 12, 3, (132, 104, 73))
        bresenham(4, 13, 13, 3, (173, 144, 104))
        feather_rows = [
            (8, 10, 2), (6, 12, 3), (5, 13, 4), (4, 13, 5),
            (4, 12, 6), (5, 12, 7), (6, 11, 8), (7, 10, 9),
            (8, 10, 10),
        ]
        for x0, x1, yy in feather_rows:
            for xx in range(x0, x1 + 1):
                edge = xx in (x0, x1) or yy in (2, 10)
                set_p(xx, yy, feather_shadow if edge else feather_mid)
        for xx, yy in ((9, 3), (8, 4), (7, 5), (6, 6), (6, 7), (7, 8), (8, 9)):
            set_p(xx, yy, feather_hi)
        bresenham(4, 13, 12, 4, feather_outline)
        bresenham(4, 13, 11, 4, (198, 174, 139))

    elif item in ("snowball", "slimeball"):
        # Shared pixel-art sphere silhouette: slimeball is a green-recolored snowball.
        if item == "snowball":
            c_spec = (255, 255, 255)
            c_hi = (242, 249, 255)
            c_mid = (214, 232, 248)
            c_lo = (164, 192, 216)
        else:
            c_spec = (212, 252, 168)
            c_hi = (146, 222, 118)
            c_mid = (86, 178, 86)
            c_lo = (48, 124, 62)
        sphere_rows = [
            (6, 9, 3),
            (4, 11, 4),
            (4, 11, 5),
            (3, 12, 6),
            (3, 12, 7),
            (3, 12, 8),
            (3, 12, 9),
            (4, 11, 10),
            (4, 11, 11),
            (6, 9, 12),
        ]
        for x0, x1, y in sphere_rows:
            for x in range(x0, x1 + 1):
                if y <= 5 and x <= 9:
                    c = c_hi
                elif y >= 10 or x >= 11:
                    c = c_lo
                else:
                    c = c_mid
                set_p(x, y, c)
        set_p(5, 5, c_spec)
        set_p(6, 5, c_spec)
        set_p(5, 6, c_spec)
        set_p(7, 4, c_hi)
        set_p(10, 10, c_lo)
        set_p(9, 11, c_lo)

    elif item == "coal":
        # Faceted dark lump of coal with cool mineral sheen
        rows = [(6, 10, 3), (4, 11, 4), (3, 12, 5), (3, 12, 6), (3, 12, 7),
                (3, 12, 8), (4, 12, 9), (4, 11, 10), (5, 10, 11), (6, 9, 12)]
        for x0, x1, y in rows:
            for x in range(x0, x1 + 1):
                if y <= 5 and x <= 8:
                    c = (68, 70, 82)
                elif y >= 10 or x >= 11:
                    c = (24, 24, 30)
                else:
                    c = (44, 44, 52)
                set_p(x, y, c)
        for hx, hy in ((5, 5), (6, 4), (7, 5), (8, 7)):
            set_p(hx, hy, (98, 102, 116))
        for dx, dy in ((10, 9), (9, 10), (7, 10)):
            set_p(dx, dy, (18, 18, 24))

    elif item == "raw_iron":
        # Knobby raw iron ore chunk with russet metallic highlights
        rows = [(6, 9, 3), (4, 11, 4), (3, 12, 5), (3, 12, 6), (4, 12, 7),
                (3, 11, 8), (4, 12, 9), (5, 11, 10), (6, 10, 11)]
        for x0, x1, y in rows:
            for x in range(x0, x1 + 1):
                c = (182, 146, 120) if (x + y) % 3 == 0 else ((136, 106, 88) if y >= 8 else (210, 178, 152))
                set_p(x, y, c)
        for hx, hy in ((5, 5), (6, 4), (8, 5), (9, 6), (6, 8)):
            set_p(hx, hy, (244, 224, 206))
        for dx, dy in ((4, 7), (10, 9), (7, 10), (11, 8)):
            set_p(dx, dy, (94, 72, 62))

    elif item == "raw_gold":
        # Gleaming raw gold nugget cluster
        rows = [(5, 9, 3), (4, 11, 4), (3, 12, 5), (3, 12, 6), (4, 12, 7),
                (3, 12, 8), (4, 11, 9), (5, 10, 10), (6, 9, 11)]
        for x0, x1, y in rows:
            for x in range(x0, x1 + 1):
                c = (248, 198, 42) if y < 8 else (196, 138, 22)
                set_p(x, y, c)
        for hx, hy in ((5, 4), (6, 4), (5, 5), (9, 5), (8, 6), (6, 8)):
            set_p(hx, hy, (255, 246, 156))
        for dx, dy in ((4, 7), (10, 8), (8, 10), (11, 6)):
            set_p(dx, dy, (148, 96, 14))

    elif "_shovel" in item:
        mat_hi, mat_mid, mat_lo = _mat_colors(item)
        bresenham(3, 12, 9, 6, wood_mid)
        bresenham(4, 12, 10, 6, wood_lo)
        set_p(3, 12, wood_hi)
        # Tapered spade head at upper-right
        for sx, sy in [
            (10, 2), (11, 2), (12, 2),
            (9, 3), (10, 3), (11, 3), (12, 3), (13, 3),
            (9, 4), (10, 4), (11, 4), (12, 4), (13, 4),
            (8, 5), (9, 5), (10, 5), (11, 5), (12, 5),
            (9, 6), (10, 6), (11, 6),
        ]:
            c = mat_hi if (sy <= 3 or sx == 9 and sy <= 4) else (mat_lo if sx >= 12 or sy == 6 else mat_mid)
            set_p(sx, sy, c)

    elif "_axe" in item:
        mat_hi, mat_mid, mat_lo = _mat_colors(item)
        bresenham(3, 12, 10, 5, wood_mid)
        bresenham(4, 12, 11, 5, wood_lo)
        set_p(3, 12, wood_hi)
        # Distinct curved axe blade
        blade = [
            (7, 2), (8, 2), (9, 2), (10, 2), (11, 2),
            (6, 3), (7, 3), (8, 3), (9, 3), (10, 3), (11, 3), (12, 3),
            (6, 4), (7, 4), (8, 4), (9, 4), (10, 4), (11, 4), (12, 4),
            (6, 5), (7, 5), (8, 5), (9, 5), (12, 5),
            (7, 6), (8, 6),
            (7, 7),
        ]
        for bx, by in blade:
            c = mat_hi if (by <= 3 or bx == 6) else (mat_lo if bx >= 11 or by >= 6 else mat_mid)
            set_p(bx, by, c)

    elif "_pickaxe" in item:
        mat_hi, mat_mid, mat_lo = _mat_colors(item)
        bresenham(3, 12, 10, 5, wood_mid)
        bresenham(4, 12, 11, 5, wood_lo)
        set_p(3, 12, wood_hi)
        head_pixels = [
            (6, 2), (7, 2), (8, 2), (9, 2), (10, 2), (11, 2),
            (5, 3), (6, 3), (7, 3), (8, 3), (9, 3), (10, 3), (11, 3), (12, 3),
            (5, 4), (6, 4), (11, 4), (12, 4), (13, 4),
            (4, 5), (5, 5), (12, 5), (13, 5),
            (12, 6), (13, 6),
            (13, 7),
        ]
        for hx, hy in head_pixels:
            if hy <= 3 or (hx, hy) in ((5, 4), (11, 4)):
                set_p(hx, hy, mat_hi)
            elif hx >= 12 or hy >= 6:
                set_p(hx, hy, mat_lo)
            else:
                set_p(hx, hy, mat_mid)

    elif "_sword" in item:
        mat_hi, mat_mid, mat_lo = _mat_colors(item)
        bresenham(7, 8, 13, 2, mat_hi)
        bresenham(8, 9, 14, 3, mat_mid)
        bresenham(9, 9, 14, 4, mat_lo)
        set_p(14, 2, mat_hi)
        set_p(13, 3, (255, 255, 255) if "diamond" in item or "iron" in item or "golden" in item else mat_hi)
        # Crossguard
        for gx, gy in ((5, 7), (6, 8), (7, 9), (8, 10), (9, 11)):
            set_p(gx, gy, wood_hi if gx <= 6 else wood_lo)
        # Hilt & pommel
        bresenham(3, 12, 6, 9, wood_mid)
        bresenham(4, 12, 6, 10, wood_lo)
        set_p(3, 12, mat_mid)

    elif item == "wooden_hoe":
        bresenham(3, 12, 11, 4, wood_mid)
        bresenham(4, 12, 11, 5, wood_lo)
        set_p(3, 12, wood_hi)
        for bx, by in [(7, 2), (8, 2), (9, 2), (10, 2), (11, 2), (12, 2), (11, 3), (12, 3), (12, 4), (12, 5)]:
            c = wood_hi if by <= 3 and bx < 12 else (wood_lo if bx == 12 or by == 5 else wood_mid)
            set_p(bx, by, c)

    elif item in ("empty_bucket", "water_bucket"):
        # Minecraft Alpha-style bucket: open top, heavy rolled lip, tapered
        # iron sides and a simple shaded interior.
        outline = (38, 43, 49)
        iron_light = (205, 213, 218)
        iron_mid = (133, 145, 154)
        iron_dark = (75, 86, 96)
        # Thin handle arch behind the bucket.
        for x, y in ((5, 4), (5, 3), (6, 2), (7, 1), (8, 1), (9, 2), (10, 3), (10, 4)):
            set_p(x, y, iron_dark)
        for x, y in ((6, 3), (7, 2), (8, 2), (9, 3)):
            set_p(x, y, iron_light)
        # Rim and dark hollow opening.
        fill_rect(3, 4, 12, 2, outline)
        fill_rect(4, 4, 10, 1, iron_light)
        fill_rect(5, 5, 8, 1, (48, 58, 67))
        # Bucket walls taper toward a narrow base.
        for y, left, right in ((6, 4, 11), (7, 4, 11), (8, 5, 10),
                               (9, 5, 10), (10, 5, 10), (11, 6, 9), (12, 6, 9)):
            set_p(left, y, outline); set_p(right, y, outline)
            for x in range(left + 1, right):
                set_p(x, y, iron_mid)
            set_p(left + 1, y, iron_light)
            set_p(right - 1, y, iron_dark)
        fill_rect(6, 13, 4, 1, outline)
        set_p(5, 7, iron_light); set_p(5, 8, (180, 191, 198))
        set_p(6, 10, (166, 178, 186))
        if item == "water_bucket":
            # Water is inset below the rim, with a bright uneven surface.
            fill_rect(5, 6, 8, 1, (35, 104, 158))
            fill_rect(5, 7, 8, 2, (46, 139, 195))
            fill_rect(6, 7, 5, 1, (122, 207, 232))
            fill_rect(6, 9, 6, 2, (34, 103, 157))
            set_p(11, 8, (87, 178, 215))

    elif item == "sugar_cane":
        # Alpha-style reed bundle: three green segmented stalks and pointed leaves.
        bresenham(5, 14, 5, 4, (65, 119, 51))
        bresenham(6, 14, 6, 4, (145, 190, 91))
        bresenham(9, 14, 9, 2, (75, 132, 57))
        bresenham(10, 14, 10, 2, (161, 199, 101))
        bresenham(13, 14, 13, 6, (70, 126, 55))
        for yy in (7, 11):
            set_p(5, yy, (55, 103, 46)); set_p(6, yy, (83, 139, 62))
            set_p(9, yy, (60, 111, 48)); set_p(10, yy, (94, 151, 67))
        bresenham(6, 5, 3, 1, (92, 158, 69))
        bresenham(9, 4, 12, 1, (104, 171, 75))
        bresenham(13, 7, 15, 3, (89, 151, 66))
        set_p(3, 1, (145, 195, 91)); set_p(12, 1, (158, 202, 100))

    elif item == "stick":
        bresenham(3, 12, 12, 3, wood_hi)
        bresenham(4, 12, 12, 4, wood_mid)
        bresenham(4, 13, 13, 4, wood_lo)

    elif item == "apple":
        fill_rect(5, 6, 10, 12, PAL["flower_red"])
        fill_rect(6, 5, 9, 13, (238, 62, 62))
        set_p(6, 6, (254, 146, 146))
        set_p(7, 6, (254, 146, 146))
        set_p(6, 7, (254, 146, 146))
        fill_rect(9, 10, 10, 12, (162, 24, 30))
        set_p(8, 3, PAL["oak_dark"])
        set_p(8, 4, PAL["spruce_dark"])
        fill_rect(9, 3, 11, 4, PAL["grass_top"])
        set_p(10, 3, PAL["grass_top_hi"])

    elif item == "carrot":
        bresenham(3, 12, 10, 5, (234, 126, 28))
        bresenham(4, 12, 11, 5, (248, 152, 50))
        bresenham(4, 13, 11, 6, (186, 86, 16))
        set_p(5, 11, (255, 188, 96))
        set_p(8, 8, (255, 188, 96))
        for gx, gy in [(11, 3), (12, 2), (12, 4), (13, 3), (11, 4)]:
            set_p(gx, gy, PAL["grass_top"])
        set_p(12, 2, PAL["grass_top_hi"])

    elif item == "bread":
        fill_rect(3, 6, 12, 11, (194, 142, 66))
        fill_rect(4, 5, 11, 10, (226, 178, 96))
        fill_rect(3, 10, 12, 11, (146, 98, 42))
        for rx in (5, 8, 10):
            set_p(rx, 6, (248, 212, 134))
            set_p(rx, 7, (240, 198, 118))

    elif "beef" in item:
        raw = "raw" in item
        hi = (232, 88, 88) if raw else (168, 96, 50)
        mid = (196, 48, 48) if raw else (126, 66, 32)
        lo = (142, 28, 32) if raw else (88, 42, 20)
        fat = (248, 224, 214) if raw else (216, 182, 142)
        fill_rect(4, 5, 11, 11, mid)
        fill_rect(5, 4, 10, 11, hi)
        fill_rect(4, 10, 11, 11, lo)
        for fx, fy in [(6, 6), (7, 6), (8, 7), (9, 8)]:
            set_p(fx, fy, fat)

    elif item in ("raw_pork", "cooked_pork"):
        raw = item == "raw_pork"
        hi = (246, 168, 164) if raw else (196, 124, 78)
        mid = (212, 104, 106) if raw else (146, 82, 50)
        lo = (164, 68, 72) if raw else (102, 54, 34)
        fill_rect(3, 5, 12, 10, mid)
        fill_rect(4, 4, 11, 7, hi)
        fill_rect(3, 9, 12, 10, lo)
        set_p(6, 6, (255, 226, 214))
        set_p(9, 7, (255, 226, 214))

    elif item == "raw_chicken":
        # Raw poultry drumstick with pale skin, exposed bone and pink meat.
        fill_rect(5, 4, 10, 10, (224, 112, 111))
        fill_rect(4, 5, 11, 9, (242, 151, 145))
        fill_rect(6, 4, 9, 6, (255, 190, 178))
        fill_rect(8, 8, 10, 10, (188, 70, 76))
        bresenham(9, 9, 13, 13, (235, 225, 207))
        set_p(13, 12, (255, 250, 230)); set_p(14, 13, (255, 250, 230))
        set_p(12, 14, (220, 215, 202)); set_p(14, 14, (220, 215, 202))
        set_p(5, 6, (255, 210, 194))

    elif item == "string":
        # Pale twisted string coil with visible crossing strands.
        for x0, x1, y in ((5,10,3),(3,12,4),(2,13,5),(2,13,6),(3,12,7),(4,11,8),(5,10,9),(6,9,10)):
            for xx in range(x0,x1+1): set_p(xx,y,(224,211,178) if y%2 else (190,174,139))
        bresenham(4, 9, 10, 3, (250,240,211)); bresenham(5, 10, 12, 5, (150,132,102))
        bresenham(4, 5, 10, 10, (244,231,198))
        set_p(7,5,(255,250,226)); set_p(8,6,(255,250,226)); set_p(9,7,(255,250,226))

    elif item == "shield":
        # Iron-rimmed wooden kite shield with raised boss and rivets.
        fill_rect(3, 2, 12, 10, (76, 51, 34))
        fill_rect(4, 2, 11, 9, (150, 99, 55))
        fill_rect(5, 3, 10, 9, (178, 124, 70))
        fill_rect(7, 3, 8, 11, (115, 74, 42))
        fill_rect(4, 3, 5, 8, (206, 213, 220))
        fill_rect(10, 3, 11, 8, (151, 160, 172))
        fill_rect(6, 10, 9, 11, (119, 82, 52))
        set_p(7,12,(91,60,40)); set_p(8,12,(91,60,40))
        set_p(5,4,(245,248,250)); set_p(10,4,(211,218,228))
        set_p(8,6,(242,208,92)); set_p(7,7,(245,220,124))

    elif item == "leather":
        fill_rect(4, 3, 11, 12, (158, 94, 48))
        fill_rect(3, 5, 12, 10, (176, 110, 58))
        fill_rect(5, 4, 10, 6, (204, 138, 78))
        fill_rect(4, 11, 11, 12, (116, 64, 30))

    elif item == "wool" or (isinstance(item, str) and item.startswith("wool_")):
        wool_colors = {
            "wool": ((252, 252, 250), (234, 234, 230), (192, 196, 204)),
            "wool_light_gray": ((224, 226, 230), (177, 181, 190), (126, 132, 143)),
            "wool_gray": ((157, 162, 170), (112, 118, 128), (75, 80, 91)),
            "wool_black": ((86, 88, 96), (54, 56, 64), (31, 32, 39)),
            "wool_brown": ((168, 119, 78), (126, 82, 52), (83, 52, 36)),
            "wool_pink": ((255, 190, 207), (238, 143, 171), (176, 91, 122)),
            "wool_cyan": ((160, 236, 235), (91, 193, 198), (52, 127, 143)),
            "wool_magenta": ((238, 160, 224), (193, 103, 180), (127, 61, 123)),
            "wool_yellow": ((255, 235, 140), (229, 190, 73), (163, 124, 43)),
        }
        w_hi, w_mid, w_lo = wool_colors.get(item, wool_colors["wool"])
        fill_rect(3, 4, 12, 11, w_mid)
        fill_rect(4, 3, 11, 12, w_hi)
        fill_rect(3, 10, 12, 12, w_lo)
        set_p(5, 5, (255, 255, 255))
        set_p(9, 6, w_hi)

    elif item == "iron_ingot":
        fill_rect(3, 6, 12, 10, (204, 208, 216))
        fill_rect(4, 5, 11, 7, (244, 246, 252))
        fill_rect(3, 9, 12, 10, (132, 138, 150))
        set_p(5, 6, (255, 255, 255))
        set_p(8, 6, (255, 255, 255))

    elif item == "gold_ingot":
        fill_rect(3, 6, 12, 10, PAL["gold"])
        fill_rect(4, 5, 11, 7, (255, 246, 146))
        fill_rect(3, 9, 12, 10, (186, 136, 20))
        set_p(5, 6, (255, 254, 210))
        set_p(9, 6, (255, 254, 210))

    elif item == "diamond":
        gem_rows = [
            (5, 10, 3), (4, 11, 4), (3, 12, 5), (4, 11, 6),
            (5, 10, 7), (6, 9, 8), (7, 8, 9), (7, 8, 10), (7, 8, 11),
        ]
        for x0, x1, y in gem_rows:
            for x in range(x0, x1 + 1):
                if y <= 4 or (y == 5 and x <= 7):
                    c = (184, 254, 255)
                elif y >= 9 or x >= 10:
                    c = (38, 162, 182)
                else:
                    c = PAL["diamond"]
                set_p(x, y, c)
        set_p(6, 4, (242, 255, 255))
        set_p(7, 5, (242, 255, 255))

    elif item == "wheat_seeds":
        # Three distinct pointed seed grains
        for cx, cy in [(4, 5), (9, 6), (6, 10)]:
            set_p(cx, cy, (194, 224, 118))
            set_p(cx + 1, cy, (144, 182, 76))
            set_p(cx + 1, cy + 1, (98, 138, 52))
            set_p(cx, cy + 1, (144, 182, 76))

    elif item == "wheat":
        bresenham(3, 13, 12, 4, (198, 166, 46))
        bresenham(4, 13, 11, 6, (170, 138, 36))
        for gx, gy in [(7, 8), (8, 7), (9, 6), (10, 5), (11, 4), (12, 3)]:
            set_p(gx, gy, PAL["flower_yellow"])
            set_p(gx, gy - 1, (254, 236, 126))
            set_p(gx + 1, gy, (220, 182, 52))

    elif item == "rotten_flesh":
        fill_rect(4, 5, 11, 11, (118, 66, 58))
        fill_rect(5, 4, 10, 10, (152, 82, 72))
        fill_rect(6, 5, 9, 8, (176, 98, 84))
        set_p(6, 6, (206, 132, 110))
        set_p(9, 8, (92, 134, 76))
        set_p(10, 9, (76, 116, 64))
        set_p(7, 10, (92, 134, 76))
        set_p(11, 11, (226, 212, 184))

    elif item == "bone":
        bresenham(4, 11, 11, 4, PAL["snow_hi"])
        bresenham(5, 12, 12, 5, PAL["snow_dark"])
        for bx, by in [(3, 11), (3, 12), (4, 13), (11, 2), (12, 3), (13, 3), (12, 4)]:
            set_p(bx, by, (255, 255, 255))

    elif item.endswith("_cap") or item.endswith("_helmet"):
        hi, mid, lo = _mat_colors(item)
        fill_rect(3, 5, 12, 11, mid)
        fill_rect(4, 3, 11, 5, hi)
        fill_rect(3, 10, 12, 11, lo)
        # Visor / face cutout
        fill_rect(6, 8, 9, 11, (0, 0, 0))
        set_p(7, 7, lo)
        set_p(8, 7, lo)
        set_p(5, 4, (255, 255, 255) if "diamond" in item or "gold" in item else hi)

    elif item.endswith("_tunic") or item.endswith("_chestplate"):
        hi, mid, lo = _mat_colors(item)
        # Shoulders & sleeves
        fill_rect(2, 3, 13, 7, mid)
        fill_rect(3, 3, 12, 4, hi)
        # Torso plate
        fill_rect(4, 4, 11, 13, mid)
        fill_rect(4, 11, 11, 13, lo)
        # Neck cutout & underarm gaps
        fill_rect(6, 3, 9, 4, (0, 0, 0))
        set_p(2, 7, lo)
        set_p(13, 7, lo)
        set_p(6, 6, hi)
        set_p(9, 6, hi)

    elif item.endswith("_leggings"):
        hi, mid, lo = _mat_colors(item)
        # Waistband
        fill_rect(4, 3, 11, 5, hi)
        fill_rect(4, 5, 11, 6, mid)
        # Left & right trouser legs separated by central gap
        fill_rect(4, 6, 6, 13, mid)
        fill_rect(9, 6, 11, 13, mid)
        fill_rect(4, 6, 4, 12, hi)
        fill_rect(9, 6, 9, 12, hi)
        fill_rect(4, 12, 6, 13, lo)
        fill_rect(9, 12, 11, 13, lo)
        set_p(6, 8, lo)
        set_p(11, 8, lo)

    elif item.endswith("_boots"):
        hi, mid, lo = _mat_colors(item)
        # Left boot
        fill_rect(3, 6, 6, 12, mid)
        fill_rect(2, 10, 6, 12, mid)
        fill_rect(3, 6, 6, 7, hi)
        fill_rect(2, 12, 6, 12, lo)
        # Right boot
        fill_rect(9, 6, 12, 12, mid)
        fill_rect(9, 10, 13, 12, mid)
        fill_rect(9, 6, 12, 7, hi)
        fill_rect(9, 12, 13, 12, lo)

    # Final material glints give tools and ingots a more dimensional, crisp
    # pixel-art finish at both inventory and hotbar sizes.
    if isinstance(item, str):
        if "_pickaxe" in item:
            for hx, hy in ((6, 2), (7, 2), (8, 3), (11, 3)):
                set_p(hx, hy, mat_hi)
            set_p(4, 11, wood_hi)
        elif "_axe" in item:
            for hx, hy in ((7, 2), (8, 2), (6, 3), (9, 3)):
                set_p(hx, hy, mat_hi)
            set_p(4, 11, wood_hi)
        elif "_shovel" in item:
            for hx, hy in ((10, 2), (11, 2), (9, 3), (10, 4)):
                set_p(hx, hy, mat_hi)
            set_p(4, 11, wood_hi)
        elif "_sword" in item:
            for hx, hy in ((13, 2), (12, 3), (11, 4), (10, 5)):
                set_p(hx, hy, (255, 255, 255) if item != "wooden_sword" else mat_hi)
        elif item in ("iron_ingot", "gold_ingot"):
            set_p(4, 5, (255, 255, 255))
            set_p(10, 6, (255, 255, 255))

    cleaned = {k: v for k, v in grid.items() if v != (0, 0, 0)}
    for (x, y), col in cleaned.items():
        s16.set_at((x, y), col)
    _apply_16x16_dark_outline(s16)

    return s16


def get_item_icon(item, size: int) -> pygame.Surface | None:
    if isinstance(item, int):
        tex = block_texture(item)
        return pygame.transform.scale(tex, (size, size)) if tex.get_width() != size else tex
    if not isinstance(item, str):
        return None
    key = f"{item}:{size}"
    if key in _ITEM_ICONS:
        return _ITEM_ICONS[key]
    s16 = _build_16x16_item_sprite(item)
    if not s16.get_bounding_rect().width:
        return None
    scaled = pygame.transform.scale(s16, (size, size))
    _ITEM_ICONS[key] = scaled
    return scaled


def draw_item_icon(surface, item, rect):
    if isinstance(item, str) and item in ("empty_bucket", "water_bucket"):
        # Use the same bucket artwork as the hotbar and inventory item sprite.
        icon = get_item_icon(item, max(16, min(rect.width, rect.height)))
        if icon is not None:
            surface.blit(icon, icon.get_rect(center=rect.center))
        return
    if item is None:
        return
    if isinstance(item, int):
        draw_block(surface, item, rect)
        return
    icon = get_item_icon(item, rect.width)
    if icon is not None:
        surface.blit(icon, rect.topleft)
    else:
        pygame.draw.rect(surface, (185, 145, 95), rect.inflate(-6, -6))


def _neighbor_is_open(tx: int, ty: int, block: int, layer: str) -> bool:
    if not in_bounds(tx, ty):
        return False
    if layer == "tree":
        nb = tree_layer[ty][tx]
        if block in LEAVES_BLOCKS:
            return nb not in LEAVES_BLOCKS
        return nb == AIR
    nb = world[ty][tx]
    if nb == AIR or nb in CUTOUT_BLOCKS:
        return True
    return not _is_same_group(block, nb)


def _draw_continuous_door(surface, block: int, rect: pygame.Rect, tx: int, ty: int):
    is_top = in_bounds(tx, ty + 1) and block_at(tx, ty + 1) in (DOOR_CLOSED, DOOR_OPEN)
    is_open = (block == DOOR_OPEN)
    frame_dark = (58, 40, 26)
    wood_dark = (104, 70, 38)
    wood_mid = (154, 110, 62)
    wood_hi = (194, 148, 88)
    hinge_col = (76, 78, 86)

    if is_open:
        # Swung-open doorway: thin side stile on the left with open passage and synchronized top/bottom trim
        stile_w = max(6, rect.w // 4)
        pygame.draw.rect(surface, frame_dark, (rect.x, rect.y, stile_w + 2, rect.h))
        pygame.draw.rect(surface, wood_mid, (rect.x + 1, rect.y, stile_w, rect.h))
        pygame.draw.rect(surface, wood_hi, (rect.x + 2, rect.y, 2, rect.h))
        pygame.draw.rect(surface, wood_dark, (rect.x + stile_w - 1, rect.y, 2, rect.h))
        if is_top:
            pygame.draw.rect(surface, frame_dark, (rect.x, rect.y, rect.w, 3))
            pygame.draw.rect(surface, hinge_col, (rect.x, rect.y + 6, 4, 4))
        else:
            pygame.draw.rect(surface, frame_dark, (rect.x, rect.bottom - 2, rect.w, 2))
            pygame.draw.rect(surface, hinge_col, (rect.x, rect.bottom - 10, 4, 4))
            pygame.draw.rect(surface, (238, 198, 82), (rect.x + stile_w - 2, rect.y + 5, 3, 4))
        return

    # Closed continuous 2-block wooden door: no seam between upper and lower halves
    door_x = rect.x + 3
    door_w = rect.w - 6
    pygame.draw.rect(surface, frame_dark, (door_x - 1, rect.y, door_w + 2, rect.h))
    pygame.draw.rect(surface, wood_mid, (door_x, rect.y, door_w, rect.h))
    pygame.draw.rect(surface, wood_hi, (door_x + 1, rect.y, 2, rect.h))
    pygame.draw.rect(surface, wood_dark, (door_x + door_w - 2, rect.y, 2, rect.h))
    if is_top:
        pygame.draw.rect(surface, frame_dark, (door_x - 1, rect.y, door_w + 2, 2))
        pygame.draw.rect(surface, wood_hi, (door_x + 1, rect.y + 2, door_w - 2, 2))
        # Upper 4-pane window cutout
        win = pygame.Rect(door_x + 4, rect.y + 6, door_w - 8, rect.h - 10)
        pygame.draw.rect(surface, wood_dark, win.inflate(2, 2))
        # True see-through glazing: alpha glass lets the world behind remain visible.
        glass = pygame.Surface(win.size, pygame.SRCALPHA)
        glass.fill((116, 190, 220, 78))
        surface.blit(glass, win.topleft)
        pygame.draw.line(surface, (216, 240, 250), (win.x + 2, win.y + 1), (win.x + 5, win.y + 1), 1)
        pygame.draw.line(surface, wood_dark, (win.centerx, win.top), (win.centerx, win.bottom), 2)
        pygame.draw.line(surface, wood_dark, (win.left, win.centery), (win.right, win.centery), 2)
        pygame.draw.rect(surface, hinge_col, (door_x - 1, rect.y + 6, 3, 5))
    else:
        pygame.draw.rect(surface, frame_dark, (door_x - 1, rect.bottom - 2, door_w + 2, 2))
        # Recessed lower wood panel
        panel = pygame.Rect(door_x + 4, rect.y + 5, door_w - 8, rect.h - 11)
        pygame.draw.rect(surface, wood_dark, panel)
        pygame.draw.rect(surface, wood_hi, panel.inflate(-2, -2))
        pygame.draw.rect(surface, wood_mid, panel.inflate(-4, -4))
        pygame.draw.rect(surface, hinge_col, (door_x - 1, rect.bottom - 11, 3, 5))
        # Single brass doorknob at waist height (top of lower half)
        pygame.draw.rect(surface, frame_dark, (door_x + door_w - 7, rect.y + 2, 5, 6))
        pygame.draw.rect(surface, (242, 202, 76), (door_x + door_w - 6, rect.y + 3, 3, 4))
        pygame.draw.rect(surface, (255, 240, 168), (door_x + door_w - 6, rect.y + 3, 2, 1))


def _draw_continuous_bed(surface, rect: pygame.Rect, tx: int, ty: int):
    # Seamless 2-block-wide bed: head on the left tile, foot on the right tile, zero center gap.
    has_left = in_bounds(tx - 1, ty) and block_at(tx - 1, ty) == BED
    has_right = in_bounds(tx + 1, ty) and block_at(tx + 1, ty) == BED
    is_foot = has_left and not has_right
    x0, y0, w, h = rect.x, rect.y, rect.w, rect.h
    wood_dark = (74, 46, 28)
    wood_mid = (128, 84, 48)
    wood_hi = (168, 118, 70)
    blanket_hi = (224, 86, 84)
    blanket_mid = (188, 52, 58)
    blanket_lo = (138, 34, 40)
    pillow_hi = (252, 248, 238)
    pillow_mid = (232, 224, 208)
    pillow_lo = (192, 182, 166)

    if not is_foot:
        # Left (head) tile: headboard post on far left, plump pillow, continuous sheet & frame to right edge
        pygame.draw.rect(surface, OUTLINE_COL, (x0 + 1, y0 + 5, 6, h - 5))
        pygame.draw.rect(surface, wood_mid, (x0 + 2, y0 + 6, 4, h - 7))
        pygame.draw.rect(surface, wood_hi, (x0 + 2, y0 + 6, 2, h - 10))
        # Continuous bed rail extending flush to x0 + w
        pygame.draw.rect(surface, OUTLINE_COL, (x0 + 5, y0 + 18, w - 5, 9))
        pygame.draw.rect(surface, wood_mid, (x0 + 5, y0 + 19, w - 5, 7))
        pygame.draw.rect(surface, wood_hi, (x0 + 5, y0 + 19, w - 5, 2))
        pygame.draw.rect(surface, wood_dark, (x0 + 5, y0 + 24, w - 5, 2))
        # Left leg
        pygame.draw.rect(surface, OUTLINE_COL, (x0 + 2, y0 + 26, 6, 6))
        pygame.draw.rect(surface, wood_dark, (x0 + 3, y0 + 26, 4, 5))
        # Plump pillow
        pygame.draw.rect(surface, OUTLINE_COL, (x0 + 6, y0 + 8, 14, 11))
        pygame.draw.rect(surface, pillow_mid, (x0 + 7, y0 + 9, 12, 9))
        pygame.draw.rect(surface, pillow_hi, (x0 + 8, y0 + 9, 10, 4))
        pygame.draw.rect(surface, pillow_lo, (x0 + 7, y0 + 16, 12, 2))
        # Red blanket starting seamlessly after pillow and extending flush to x0 + w
        pygame.draw.rect(surface, OUTLINE_COL, (x0 + 19, y0 + 10, w - 19, 11))
        pygame.draw.rect(surface, blanket_mid, (x0 + 20, y0 + 11, w - 20, 9))
        pygame.draw.rect(surface, blanket_hi, (x0 + 20, y0 + 11, w - 20, 3))
        pygame.draw.rect(surface, blanket_lo, (x0 + 20, y0 + 18, w - 20, 2))
        # White folded blanket collar
        pygame.draw.rect(surface, pillow_hi, (x0 + 20, y0 + 11, 4, 9))
    else:
        # Right (foot) tile: blanket & rail continue flush from x0 to footboard post on far right
        pygame.draw.rect(surface, OUTLINE_COL, (x0, y0 + 18, w - 5, 9))
        pygame.draw.rect(surface, wood_mid, (x0, y0 + 19, w - 5, 7))
        pygame.draw.rect(surface, wood_hi, (x0, y0 + 19, w - 5, 2))
        pygame.draw.rect(surface, wood_dark, (x0, y0 + 24, w - 5, 2))
        # Continuous red blanket flush from x0 to footboard
        pygame.draw.rect(surface, OUTLINE_COL, (x0, y0 + 10, w - 6, 11))
        pygame.draw.rect(surface, blanket_mid, (x0, y0 + 11, w - 6, 9))
        pygame.draw.rect(surface, blanket_hi, (x0, y0 + 11, w - 6, 3))
        pygame.draw.rect(surface, blanket_lo, (x0, y0 + 18, w - 6, 2))
        # Subtle quilt stitching
        pygame.draw.line(surface, blanket_lo, (x0 + 10, y0 + 12), (x0 + 10, y0 + 18), 1)
        pygame.draw.line(surface, blanket_lo, (x0 + 19, y0 + 12), (x0 + 19, y0 + 18), 1)
        # Footboard post & right leg
        pygame.draw.rect(surface, OUTLINE_COL, (x0 + w - 7, y0 + 10, 6, h - 10))
        pygame.draw.rect(surface, wood_mid, (x0 + w - 6, y0 + 11, 4, h - 12))
        pygame.draw.rect(surface, wood_hi, (x0 + w - 6, y0 + 11, 2, h - 14))
        pygame.draw.rect(surface, OUTLINE_COL, (x0 + w - 8, y0 + 26, 6, 6))
        pygame.draw.rect(surface, wood_dark, (x0 + w - 7, y0 + 26, 4, 5))


def _draw_connected_fence(surface, rect: pygame.Rect, tx: int, ty: int):
    conn_l = in_bounds(tx - 1, ty) and (is_fence_at(tx - 1, ty) or solid_at(tx - 1, ty))
    conn_r = in_bounds(tx + 1, ty) and (is_fence_at(tx + 1, ty) or solid_at(tx + 1, ty))
    x0, y0, w, h = rect.x, rect.y, rect.w, rect.h
    # Left rails
    if conn_l:
        for ry in (y0 + 7, y0 + 19):
            pygame.draw.rect(surface, OUTLINE_COL, (x0, ry - 1, w // 2, 7))
            pygame.draw.rect(surface, PAL["plank_mid"], (x0, ry, w // 2, 5))
            pygame.draw.rect(surface, PAL["plank_hi"], (x0, ry, w // 2, 2))
    # Right rails
    if conn_r:
        for ry in (y0 + 7, y0 + 19):
            pygame.draw.rect(surface, OUTLINE_COL, (x0 + w // 2, ry - 1, w - w // 2, 7))
            pygame.draw.rect(surface, PAL["plank_mid"], (x0 + w // 2, ry, w - w // 2, 5))
            pygame.draw.rect(surface, PAL["plank_hi"], (x0 + w // 2, ry, w - w // 2, 2))
    # Central vertical fence post
    px = x0 + w // 2 - 4
    pygame.draw.rect(surface, OUTLINE_COL, (px - 1, y0 + 1, 10, h - 1))
    pygame.draw.rect(surface, PAL["plank_mid"], (px, y0 + 2, 8, h - 2))
    pygame.draw.rect(surface, PAL["plank_hi"], (px, y0 + 2, 2, h - 2))
    pygame.draw.rect(surface, PAL["plank_dark"], (px + 6, y0 + 2, 2, h - 2))


def _draw_growth_crop(surface, block: int, rect: pygame.Rect, tx: int, ty: int):
    t = crop_growth.get((tx, ty), 0.0)
    stage = 3 if t >= 8.0 else (2 if t >= 5.0 else (1 if t >= 2.2 else 0))
    x0, y0, w, h = rect.x, rect.y, rect.w, rect.h
    if block == WHEAT_CROP:
        heights = (6, 12, 19, 25)[stage]
        stalk_col = ((78, 146, 56), (96, 162, 54), (154, 174, 52), (206, 172, 46))[stage]
        tip_col = ((116, 186, 74), (144, 196, 68), (204, 206, 68), (248, 224, 92))[stage]
        for sx in (5, 11, 18, 24):
            top_y = y0 + h - heights
            pygame.draw.rect(surface, OUTLINE_COL, (x0 + sx - 1, top_y - 1, 5, heights + 1))
            pygame.draw.rect(surface, stalk_col, (x0 + sx, top_y, 3, heights))
            if stage >= 2:
                pygame.draw.rect(surface, tip_col, (x0 + sx, top_y, 3, 6 if stage == 3 else 4))
    else:
        # Carrot crop: leafy green tops grow taller, mature stage shows orange carrot shoulders
        leaf_h = (5, 9, 13, 16)[stage]
        for cx in (6, 15, 24):
            top_y = y0 + h - leaf_h
            pygame.draw.rect(surface, OUTLINE_COL, (x0 + cx - 2, top_y - 1, 7, leaf_h + 1))
            pygame.draw.rect(surface, PAL["grass_edge"], (x0 + cx - 1, top_y, 5, leaf_h))
            pygame.draw.rect(surface, PAL["grass_top_hi"], (x0 + cx, top_y, 3, max(2, leaf_h // 2)))
            if stage >= 2:
                car_h = 7 if stage == 3 else 4
                pygame.draw.rect(surface, (238, 128, 28), (x0 + cx - 1, y0 + h - car_h, 5, car_h))
                pygame.draw.rect(surface, (254, 164, 62), (x0 + cx, y0 + h - car_h, 2, car_h - 1))


_DEPTH_SHADE_CACHE: dict[tuple[int, int, int], pygame.Surface] = {}
_FOG_TILE_CACHE: pygame.Surface | None = None

def _cached_depth_shade(size, alpha):
    key = (int(size[0]), int(size[1]), int(alpha))
    shade = _DEPTH_SHADE_CACHE.get(key)
    if shade is None:
        shade = pygame.Surface((key[0], key[1]), pygame.SRCALPHA)
        shade.fill((8, 10, 18, key[2]))
        _DEPTH_SHADE_CACHE[key] = shade
    return shade

def _cached_fog_tile():
    global _FOG_TILE_CACHE
    if _FOG_TILE_CACHE is None:
        _FOG_TILE_CACHE = pygame.Surface((TILE, TILE), pygame.SRCALPHA)
        _FOG_TILE_CACHE.fill((20, 23, 34, 112))
    return _FOG_TILE_CACHE

def draw_block(surface, block, rect, tx=None, ty=None, layer="world"):
    if block == AIR:
        return
    if block in (DOOR_CLOSED, DOOR_OPEN) and layer == "tree" and tx is not None and ty is not None:
        # Facade doors are painted as a complete flat silhouette on the scenery
        # layer; they never occupy collision tiles in the playable world.
        door_rect = pygame.Rect(rect.x + 5, rect.y - TILE + 3, rect.w - 10, TILE * 2 - 3)
        pygame.draw.rect(surface, (54, 38, 28), door_rect)
        pygame.draw.rect(surface, (139, 91, 52), door_rect.inflate(-4, -2))
        pygame.draw.line(surface, (191, 143, 83), (door_rect.x + 4, door_rect.y + 4),
                         (door_rect.x + 4, door_rect.bottom - 5), 2)
        pygame.draw.line(surface, (84, 54, 35), (door_rect.centerx, door_rect.y + 5),
                         (door_rect.centerx, door_rect.bottom - 5), 1)
        pygame.draw.circle(surface, (235, 190, 91), (door_rect.right - 5, door_rect.centery), 2)
        return
    if block in (DOOR_CLOSED, DOOR_OPEN) and tx is not None and ty is not None:
        _draw_continuous_door(surface, block, rect, tx, ty)
        return
    if block == BED and tx is not None and ty is not None:
        _draw_continuous_bed(surface, rect, tx, ty)
        return
    if block == FENCE and tx is not None and ty is not None:
        _draw_connected_fence(surface, rect, tx, ty)
        return
    if block == SUGAR_CANE and tx is not None and ty is not None:
        # Draw the cane as a continuous reed across stacked cells. Segment
        # joints are inset from tile boundaries, so stacked pieces never show gaps.
        sway = int(math.sin(world_time * 0.8 + tx * 0.31) * 0.35)
        cx = rect.centerx + sway
        pygame.draw.rect(surface, (63, 112, 49), (cx - 4, rect.y, 8, rect.h))
        pygame.draw.rect(surface, (116, 163, 70), (cx - 2, rect.y, 4, rect.h))
        pygame.draw.line(surface, (177, 207, 112), (cx - 1, rect.y), (cx - 1, rect.bottom - 1), 1)
        above = ty > 0 and (world[ty - 1][tx] == SUGAR_CANE or tree_layer[ty - 1][tx] == SUGAR_CANE)
        below = ty + 1 < WORLD_H and (world[ty + 1][tx] == SUGAR_CANE or tree_layer[ty + 1][tx] == SUGAR_CANE)
        if not above:
            pygame.draw.line(surface, (83, 143, 58), (cx - 2, rect.y + 3), (cx - 8, rect.y - 3), 2)
            pygame.draw.line(surface, (103, 166, 69), (cx + 2, rect.y + 5), (cx + 8, rect.y - 1), 2)
        if not below:
            pygame.draw.line(surface, (62, 112, 49), (cx - 4, rect.bottom - 1), (cx + 3, rect.bottom - 1), 1)
        # A subtle node in the middle of each segment, never at its edges.
        pygame.draw.line(surface, (61, 111, 48), (cx - 4, rect.y + rect.h // 2), (cx + 3, rect.y + rect.h // 2), 1)
        return
    if block == KELP and tx is not None and ty is not None:
        # Continuous vertical kelp: adjacent tiles share a single uninterrupted stalk.
        above = ty > 0 and tree_layer[ty - 1][tx] == KELP
        below = ty < WORLD_H - 1 and tree_layer[ty + 1][tx] == KELP
        base_x = rect.centerx
        sway = int(math.sin(world_time * 2.0 + tx * 0.7) * 2)
        stalk_rect = pygame.Rect(base_x - 3 + sway, rect.y, 6, rect.h)
        pygame.draw.rect(surface, (25, 91, 64), stalk_rect)
        pygame.draw.line(surface, (81, 157, 99), (stalk_rect.left + 1, rect.y), (stalk_rect.left + 1, rect.bottom - 1), 2)
        pygame.draw.line(surface, (17, 68, 51), (stalk_rect.right - 1, rect.y), (stalk_rect.right - 1, rect.bottom - 1), 1)
        # Fronds overlap the joins naturally; the stalk itself has no tile caps.
        for fy, side in ((6, -1), (18, 1)):
            if (fy == 6 and above) or (fy == 18 and below):
                continue
            tip_x = base_x + sway + side * 9
            pygame.draw.line(surface, (45, 126, 78), (base_x + sway, rect.y + fy), (tip_x, rect.y + fy - 4), 2)
            pygame.draw.line(surface, (99, 177, 111), (tip_x, rect.y + fy - 4), (tip_x + side * 3, rect.y + fy - 8), 1)
        return
    if block == WATER:
        water_tex = block_texture(WATER)
        if rect.size == water_tex.get_size():
            surface.blit(water_tex, rect.topleft)
        else:
            surface.blit(pygame.transform.scale(water_tex, rect.size), rect.topleft)
        # Subtle caustics are anchored to world coordinates, not repeated per
        # tile, so adjacent cells read as one continuous body of water.
        if tx is not None and ty is not None:
            phase = (tx * 13 + ty * 7) % 29
            if phase in (0, 1, 2):
                cx = rect.x + ((tx * 11 + ty * 3) % max(1, rect.w - 8))
                cy = rect.y + 8 + ((ty * 5 + tx) % max(1, rect.h - 12))
                pygame.draw.line(surface, (73, 157, 215), (cx, cy), (min(rect.right - 1, cx + 5), cy), 1)
            above_water = ty > 0 and (world[ty - 1][tx] == WATER or tree_layer[ty - 1][tx] == WATER)
            flow_level = _WATER_FLOW_LEVELS.get((tx, ty)) if tx is not None and ty is not None else None
            is_flowing = flow_level is not None and (tx, ty) not in _WATER_SOURCE_TILES
            if is_flowing:
                # Alpha-style moving streaks: vertical ribbons in falling columns,
                # short horizontal ripples on lateral flow. Their phase is shared
                # by world coordinates so seams do not flicker between tiles.
                phase = int(world_time * (19.0 if above_water else 14.0)) % max(1, rect.h if above_water else rect.w)
                if above_water:
                    for sx in (rect.x + 6, rect.x + 14, rect.x + 23, rect.x + 29):
                        sy = rect.y + ((phase + sx // 6 * 7) % max(1, rect.h - 7))
                        pygame.draw.line(surface, (65, 151, 211), (sx, sy), (sx - 1, min(rect.bottom - 2, sy + 7)), 2)
                        pygame.draw.line(surface, (151, 218, 242), (sx + 1, sy + 1), (sx, min(rect.bottom - 2, sy + 5)), 1)
                    # Bright broken foam where a falling column meets a pool.
                    if ty + 1 < WORLD_H and world[ty + 1][tx] == WATER and (ty + 2 >= WORLD_H or world[ty + 2][tx] != WATER):
                        pygame.draw.line(surface, (190, 235, 249), (rect.x + 3, rect.bottom - 3), (rect.right - 4, rect.bottom - 3), 2)
                else:
                    for sy in (rect.y + 9, rect.y + 21):
                        sx = rect.x + ((phase + sy // 9 * 7) % max(1, rect.w - 7))
                        pygame.draw.line(surface, (74, 162, 218), (sx, sy), (min(rect.right - 2, sx + 6), sy - 1), 2)
                        pygame.draw.line(surface, (139, 211, 239), (sx + 1, sy - 2), (min(rect.right - 2, sx + 4), sy - 2), 1)
            if not above_water:
                pygame.draw.line(surface, (112, 211, 246),
                                 (rect.x, rect.y + 1), (rect.right - 1, rect.y + 1), 2)
                pygame.draw.line(surface, (211, 246, 255),
                                 (rect.x + 2, rect.y), (min(rect.right - 3, rect.x + 11), rect.y), 1)
        return
    if block in (WHEAT_CROP, CARROT_CROP) and tx is not None and ty is not None:
        _draw_growth_crop(surface, block, rect, tx, ty)
        return
    biome_name = biome_map[tx] if tx is not None and 0 <= tx < len(biome_map) else None
    texture = _get_biome_block_texture(block, biome_name, block_texture(block))
    if rect.size == (TILE, TILE):
        surface.blit(texture, rect.topleft)
    else:
        scaled_key = (block, biome_name, rect.w, rect.h)
        scaled = _SCALED_BLOCK_TEXTURES.get(scaled_key)
        if scaled is None:
            scaled = pygame.transform.scale(texture, rect.size)
            _SCALED_BLOCK_TEXTURES[scaled_key] = scaled
        surface.blit(scaled, rect.topleft)

    if tx is not None and ty is not None and block in WALL_BLOCKS:
        # Terraria-style background walls connect seamlessly to adjacent walls and
        # draw a subtle recessed edge border only on exposed outer sides.
        border_col = (52, 36, 22) if block == WOOD_WALL else (36, 36, 44)
        if not (in_bounds(tx, ty - 1) and tree_layer[ty - 1][tx] in WALL_BLOCKS):
            pygame.draw.rect(surface, border_col, (rect.x, rect.y, rect.w, 2))
        if not (in_bounds(tx, ty + 1) and tree_layer[ty + 1][tx] in WALL_BLOCKS):
            pygame.draw.rect(surface, border_col, (rect.x, rect.bottom - 2, rect.w, 2))
        if not (in_bounds(tx - 1, ty) and tree_layer[ty][tx - 1] in WALL_BLOCKS):
            pygame.draw.rect(surface, border_col, (rect.x, rect.y, 2, rect.h))
        if not (in_bounds(tx + 1, ty) and tree_layer[ty][tx + 1] in WALL_BLOCKS):
            pygame.draw.rect(surface, border_col, (rect.right - 2, rect.y, 2, rect.h))
        return

    if tx is not None and ty is not None and block not in CUTOUT_BLOCKS:
        exp_t = _neighbor_is_open(tx, ty - 1, block, layer)
        exp_b = _neighbor_is_open(tx, ty + 1, block, layer)
        exp_l = _neighbor_is_open(tx - 1, ty, block, layer)
        exp_r = _neighbor_is_open(tx + 1, ty, block, layer)
        ov = _get_exposed_edge_overlay(rect.size, exp_t, exp_b, exp_l, exp_r)
        if ov is not None:
            surface.blit(ov, rect.topleft)

    if tx is not None and ty is not None and 0 <= tx < len(surface_map):
        depth = max(0, ty - surface_map[tx])
        darkness = min(0.32, depth * 0.011)
        if darkness > 0.0:
            surface.blit(_cached_depth_shade(rect.size, int(255 * darkness)), rect.topleft)


def draw_mining_cracks(surface, rect, progress_ratio):
    stage = min(7, int(progress_ratio * 8))
    if stage <= 0:
        return
    cx, cy = rect.centerx, rect.centery
    lines = [
        [(cx, cy), (cx - 6, cy - 6)], [(cx, cy), (cx + 7, cy - 4)],
        [(cx, cy), (cx - 5, cy + 8)], [(cx, cy), (cx + 8, cy + 7)],
        [(cx - 6, cy - 6), (rect.left + 3, rect.top + 4)],
        [(cx + 7, cy - 4), (rect.right - 3, rect.top + 6)],
        [(cx - 5, cy + 8), (rect.left + 4, rect.bottom - 3)],
        [(cx + 8, cy + 7), (rect.right - 4, rect.bottom - 3)],
    ]
    for seg in lines[: stage + 1]:
        pygame.draw.line(surface, OUTLINE_COL, seg[0], seg[1], 2)


# ---------------------------------------------------------------------------
# Steve-Like Player Avatar & More Grounded Animal/Hostile Sprites
# ---------------------------------------------------------------------------

def _tint_hit(col: tuple[int, int, int], flash: bool) -> tuple[int, int, int]:
    if not flash:
        return col
    return (
        min(255, int(col[0] * 0.35 + 255 * 0.65)),
        min(255, int(col[1] * 0.25 + 95 * 0.75)),
        min(255, int(col[2] * 0.25 + 95 * 0.75)),
    )


def _draw_bow_overlay(target_surface, cx: int, cy: int, dir_sign: int, draw_amount: float = 0.7):
    bow_col = (162, 116, 54)
    hi_col = (212, 166, 92)
    str_col = (238, 240, 246)
    arc_x = cx + dir_sign * 7
    top_y = cy - 11
    bot_y = cy + 11
    mid_x = arc_x + dir_sign * 5
    pygame.draw.line(target_surface, OUTLINE_COL, (arc_x, top_y), (mid_x, cy), 4)
    pygame.draw.line(target_surface, OUTLINE_COL, (mid_x, cy), (arc_x, bot_y), 4)
    pygame.draw.line(target_surface, bow_col, (arc_x, top_y), (mid_x, cy), 2)
    pygame.draw.line(target_surface, bow_col, (mid_x, cy), (arc_x, bot_y), 2)
    pygame.draw.line(target_surface, hi_col, (arc_x, top_y), (mid_x, cy), 1)
    pull_x = arc_x - dir_sign * int(2 + 5 * max(0.0, min(1.0, draw_amount)))
    pygame.draw.line(target_surface, str_col, (arc_x, top_y), (pull_x, cy), 1)
    pygame.draw.line(target_surface, str_col, (pull_x, cy), (arc_x, bot_y), 1)
    if draw_amount > 0.15:
        tip_x = arc_x + dir_sign * 9
        pygame.draw.line(target_surface, (152, 108, 48), (pull_x, cy), (tip_x, cy), 2)
        pygame.draw.circle(target_surface, (232, 236, 244), (tip_x, cy), 2)


def _armor_palette(name: str | None):
    if not name or not isinstance(name, str):
        return None
    if "diamond" in name:
        return (164, 252, 255), (72, 218, 234), (36, 148, 172)
    if "gold" in name:
        return (255, 246, 148), (244, 196, 42), (176, 124, 18)
    if "iron" in name:
        return (244, 246, 252), (202, 206, 214), (132, 138, 148)
    if "leather" in name:
        return (202, 134, 74), (158, 94, 46), (108, 60, 24)
    return None


def _finalize_pixel_sprite(s16: pygame.Surface, target_surface, dest_x: int, dest_y: int, scale: int = 4, flip_x: bool = False):
    w, h = s16.get_size()
    opaque = set()
    for yy in range(h):
        for xx in range(w):
            if s16.get_at((xx, yy))[3] > 0:
                opaque.add((xx, yy))
    for xx, yy in list(opaque):
        for nx, ny in ((xx - 1, yy), (xx + 1, yy), (xx, yy - 1), (xx, yy + 1)):
            if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in opaque:
                s16.set_at((nx, ny), OUTLINE_COL)
    if flip_x:
        s16 = pygame.transform.flip(s16, True, False)
    scaled = pygame.transform.scale(s16, (w * scale, h * scale))
    target_surface.blit(scaled, (dest_x, dest_y))
    return scaled


def _render_heroic_avatar_sprite(
    target_surface, x, y, dir_sign, anim_t, is_moving, is_grounded, vel_y,
    swing_t, swing_kind, held_item, off_item=None, scale=1.0,
    palette_override=None, mob_style=None, use_equipment=True,
):
    """Render a clean, classic block-person sprite with Steve-like proportions."""
    sprite = pygame.Surface((16, 32), pygame.SRCALPHA)

    def px(gx, gy, col):
        if 0 <= gx < 16 and 0 <= gy < 32:
            sprite.set_at((gx, gy), col)

    def box(gx, gy, gw, gh, col):
        for yy in range(gy, gy + gh):
            for xx in range(gx, gx + gw):
                px(xx, yy, col)

    palette_override = palette_override or {}
    skin_hi = palette_override.get("skin_hi", (232, 190, 151))
    skin_mid = palette_override.get("skin_mid", (203, 153, 112))
    skin_lo = palette_override.get("skin_lo", (153, 103, 73))
    hair_hi = palette_override.get("hair_hi", (119, 79, 48))
    hair_mid = palette_override.get("hair_mid", (82, 53, 34))
    hair_lo = palette_override.get("hair_lo", (49, 34, 27))
    shirt_hi = palette_override.get("shirt_hi", (102, 158, 184))
    shirt_mid = palette_override.get("shirt_mid", (62, 119, 151))
    shirt_lo = palette_override.get("shirt_lo", (39, 76, 111))
    belt_col = palette_override.get("belt", (94, 65, 43))
    pants_hi = palette_override.get("pants_hi", (91, 111, 158))
    pants_mid = palette_override.get("pants_mid", (58, 76, 124))
    pants_lo = palette_override.get("pants_lo", (35, 49, 88))
    boot_lo = palette_override.get("boots", (55, 43, 37))

    gait_phase = anim_t * 1.12
    walk = math.sin(gait_phase)
    walk_cos = math.cos(gait_phase)
    stride = int(round(walk * (2.0 if is_moving else 0.0)))
    # A small idle breath keeps the avatar alive without making it wobble.
    idle_breath = int(round(math.sin(anim_t * 1.7) * 0.45)) if not is_moving and is_grounded else 0
    airborne_rise = not is_grounded and vel_y < -35
    airborne_fall = not is_grounded and vel_y > 65
    lift = -1 if airborne_rise else (1 if airborne_fall else 0)
    bob = (-1 if is_moving and abs(walk) > 0.58 else idle_breath) + lift
    head_y = max(0, min(1, bob))

    # Classic 8x8 square head with a simple hair cap and clean face.
    box(4, head_y, 8, 8, skin_mid)
    box(4, head_y, 8, 1, skin_hi)
    box(4, head_y + 7, 8, 1, skin_lo)
    if mob_style == "skeleton":
        box(4, head_y, 8, 8, (211, 207, 194))
        box(4, head_y, 8, 1, (239, 235, 222))
        box(5, head_y + 4, 2, 2, (37, 35, 35))
        box(9, head_y + 4, 2, 2, (37, 35, 35))
        box(7, head_y + 6, 2, 1, (108, 101, 92))
    else:
        box(4, head_y, 8, 2, hair_hi)
        box(4, head_y + 1, 2, 6, hair_mid)
        box(10, head_y + 1, 2, 6, hair_mid)
        box(6, head_y + 2, 4, 1, hair_mid)
        px(5, head_y + 3, hair_lo)
        if use_equipment and armor_slots.get("head"):
            head_arm = _armor_palette(armor_slots["head"][0])
        else:
            head_arm = None
        px(6, head_y + 4, (247, 247, 239))
        px(7, head_y + 4, (45, 77, 119))
        px(10, head_y + 4, (247, 247, 239))
        px(11, head_y + 4, (45, 77, 119))
        px(8, head_y + 6, skin_lo)
        px(9, head_y + 6, skin_lo)
        if head_arm:
            h_hi, h_mid, h_lo = head_arm
            box(4, head_y, 8, 3, h_mid)
            box(4, head_y, 8, 2, h_hi)
            box(4, head_y + 3, 2, 4, h_mid)
            box(10, head_y + 3, 2, 4, h_lo)
            px(7, head_y + 3, h_lo)
            px(8, head_y + 3, h_lo)

    # Square shoulders, 8x12 torso and clearly separated 4px-wide arms.
    torso_y = 8 + bob
    box(4, torso_y, 8, 12, shirt_mid)
    box(4, torso_y, 8, 1, shirt_hi)
    box(4, torso_y + 2, 2, 5, shirt_hi)
    box(10, torso_y + 2, 2, 6, shirt_lo)
    box(4, torso_y + 10, 8, 2, belt_col if mob_style != "skeleton" else (104, 98, 88))
    px(7, torso_y + 4, shirt_hi)
    if mob_style == "skeleton":
        rib = (119, 113, 103)
        for ry in (torso_y + 2, torso_y + 5, torso_y + 8):
            box(5, ry, 6, 1, (232, 228, 216))
            px(5, ry, rib)
            px(10, ry, rib)

    # Both arms are independently articulated; one moves during mining/attacks.
    if swing_t > 0:
        swing_phase = min(1.0, max(0.0, swing_t / (0.34 if swing_kind == "mine" else 0.28)))
        # Raise the tool arm into a readable wind-up, then drive it down.
        swing = -4 if swing_phase > 0.52 else 2
    elif not is_grounded:
        swing = -1 if airborne_rise else 1
    else:
        swing = int(round(-walk * 2.0)) if is_moving else 0
    left_arm_x, right_arm_x = 0, 12
    held_arm_x = right_arm_x if dir_sign > 0 else left_arm_x
    free_arm_x = left_arm_x if dir_sign > 0 else right_arm_x
    arm_drop = max(-1, min(1, swing))
    free_arm_swing = int(round(-walk * 2.0)) if is_moving and swing_t <= 0 else (1 if airborne_fall else 0)
    free_arm_y = torso_y + 1 + free_arm_swing
    held_arm_y = torso_y + 1 + arm_drop + (int(round(walk * 1.2)) if is_moving and swing_t <= 0 else 0)
    box(free_arm_x, free_arm_y, 4, 9, shirt_mid)
    box(free_arm_x, free_arm_y, 1, 7, shirt_hi)
    box(free_arm_x, free_arm_y + 8, 4, 3, skin_mid)
    box(held_arm_x, held_arm_y, 4, 9, shirt_mid)
    box(held_arm_x, held_arm_y, 1, 7, shirt_hi)
    box(held_arm_x, held_arm_y + 8, 4, 3, skin_mid)
    px(held_arm_x + 1, held_arm_y + 9, skin_hi)

    chest_arm = _armor_palette(armor_slots.get("chest", [None])[0] if use_equipment and armor_slots.get("chest") else None)
    if chest_arm:
        a_hi, a_mid, a_lo = chest_arm
        box(4, torso_y, 8, 12, a_mid)
        box(4, torso_y, 8, 2, a_hi)
        box(4, torso_y + 10, 8, 2, a_lo)
        box(0, torso_y + 1, 4, 6, a_mid)
        box(12, torso_y + 1, 4, 6, a_mid)

    # Two independently animated legs. The feet lift and reach forward on
    # alternating half-steps; airborne poses tuck the legs slightly.
    leg_y = torso_y + 12
    left_dx = max(-1, min(1, int(round(walk * 1.35)))) if is_moving else 0
    right_dx = -left_dx
    left_lift = -2 if is_moving and walk_cos > 0.15 else (1 if airborne_fall else 0)
    right_lift = -2 if is_moving and walk_cos < -0.15 else (1 if airborne_rise else 0)
    box(4 + left_dx, leg_y + left_lift, 4, 12, pants_mid)
    box(4 + left_dx, leg_y + left_lift, 1, 8, pants_hi)
    box(4 + left_dx, leg_y + 9 + left_lift, 4, 3, boot_lo)
    box(8 + right_dx, leg_y + right_lift, 4, 12, pants_mid)
    box(8 + right_dx, leg_y + right_lift, 1, 8, pants_hi)
    box(8 + right_dx, leg_y + 9 + right_lift, 4, 3, boot_lo)

    leg_arm = _armor_palette(armor_slots.get("legs", [None])[0] if use_equipment and armor_slots.get("legs") else None)
    feet_arm = _armor_palette(armor_slots.get("feet", [None])[0] if use_equipment and armor_slots.get("feet") else None)
    if leg_arm:
        l_hi, l_mid, l_lo = leg_arm
        box(4 + left_dx, leg_y + left_lift, 4, 8, l_mid)
        box(4 + left_dx, leg_y + left_lift, 4, 1, l_hi)
        box(8 + right_dx, leg_y + right_lift, 4, 8, l_mid)
        box(8 + right_dx, leg_y + right_lift, 4, 1, l_hi)
    if feet_arm:
        f_hi, f_mid, f_lo = feet_arm
        box(4 + left_dx, leg_y + 9 + left_lift, 4, 3, f_mid)
        box(4 + left_dx, leg_y + 9 + left_lift, 4, 1, f_hi)
        box(8 + right_dx, leg_y + 9 + right_lift, 4, 3, f_mid)
        box(8 + right_dx, leg_y + 9 + right_lift, 4, 1, f_hi)

    px_scale = max(1, int(round(2 * scale)))
    flip = dir_sign < 0
    dest_x = x - (16 * px_scale - PLAYER_W) // 2
    dest_y = y + PLAYER_H - 32 * px_scale
    _finalize_pixel_sprite(sprite, target_surface, dest_x, dest_y, scale=px_scale, flip_x=flip)

    # Offhand equipment is anchored to the free arm so it reads as something
    # the character is actually carrying, rather than a tiny floating icon.
    if off_item is not None and item_count(off_item) > 0:
        # The sprite body is horizontally flipped for left-facing movement.
        # Anchor the offhand at the mirrored outer wrist instead of using the
        # old asymmetric screen offset that detached the shield from the arm.
        free_hand_x = x + (0 if dir_sign > 0 else 22)
        free_hand_y = y + 34 + bob * px_scale
        if off_item == "shield":
            shield_icon = get_item_icon(off_item, 34)
            if shield_icon is not None:
                shield_icon = pygame.transform.scale(shield_icon, (34, 42))
                if dir_sign < 0:
                    shield_icon = pygame.transform.flip(shield_icon, True, False)
                # Overlap the forearm and hand; shield sits on the player's
                # leading side consistently, regardless of facing direction.
                sx = free_hand_x - (25 if dir_sign > 0 else 9)
                sy = free_hand_y - 18
                shadow = pygame.Surface(shield_icon.get_size(), pygame.SRCALPHA)
                shadow.blit(shield_icon, (1, 2))
                tint = pygame.Surface(shield_icon.get_size(), pygame.SRCALPHA)
                tint.fill((12, 15, 20, 115))
                shadow.blit(tint, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
                target_surface.blit(shadow, (sx - 1, sy + 1))
                target_surface.blit(shield_icon, (sx, sy))
                # Grip/hand detail visually connects the shield to the arm.
                grip_x = free_hand_x - (1 if dir_sign > 0 else 5)
                pygame.draw.rect(target_surface, (177, 126, 91), (grip_x, free_hand_y + 1, 6, 6))
                pygame.draw.rect(target_surface, (224, 177, 133), (grip_x + 1, free_hand_y + 2, 3, 2))
        else:
            off_icon = get_item_icon(off_item, 20)
            if off_icon is not None:
                ox = free_hand_x - 7
                oy = free_hand_y - 2
                target_surface.blit(off_icon, (ox - 1, oy + 1))
                target_surface.blit(off_icon, (ox, oy))

    if held_item is not None and item_count(held_item) > 0:
        hand_x = x + (17 if dir_sign > 0 else -8)
        hand_y = y + 39 + bob * px_scale
        if held_item == "bow":
            _draw_bow_overlay(target_surface, hand_x, hand_y, dir_sign, 0.85 if swing_t > 0 else 0.45)
        else:
            icon = get_item_icon(held_item, 12)
            if icon is not None:
                spr = pygame.transform.flip(icon, True, False) if flip else icon
                if swing_t > 0 and swing_kind == "mine":
                    angle = -38 if swing_t > 0.12 else 24
                    spr = pygame.transform.rotate(spr, angle * (1 if dir_sign > 0 else -1))
                target_surface.blit(spr, (x + (15 if dir_sign > 0 else -7), y + 40 + bob * px_scale))

def draw_animal_sprite(surface, animal, ax, ay):
    is_sheep = animal["kind"] == "sheep"
    flashing = animal.get("hit_flash", 0.0) > 0.0
    dir_sign = -1 if animal.get("roam_dir", 1) < 0 else 1
    step = int(round(math.sin(animal.get("anim_t", 0.0)) * 1.5))

    s16 = pygame.Surface((16, 12), pygame.SRCALPHA)

    def px(gx, gy, col):
        if 0 <= gx < 16 and 0 <= gy < 12:
            s16.set_at((gx, gy), _tint_hit(col, flashing))

    def box(gx, gy, gw, gh, col):
        for yy in range(gy, gy + gh):
            for xx in range(gx, gx + gw):
                px(xx, yy, col)

    if animal["kind"] == "chicken":
        # Compact, clearly readable Minecraft-style chicken: rounded white body,
        # separate head, red wattle/comb, yellow beak and feet, dark eye and wing.
        ink=(48, 43, 39); feather_hi=(255, 253, 241); feather=(238, 235, 218); feather_lo=(190, 190, 180)
        box(3, 5, 8, 5, feather); box(4, 4, 7, 1, feather_hi)
        box(3, 8, 8, 2, feather_lo); box(4, 6, 6, 3, feather_hi)
        box(5, 6, 5, 3, (247, 245, 232))
        # wing detail
        box(5, 7, 4, 2, feather); px(5, 7, feather_hi); px(8, 8, feather_lo)
        # head and neck
        box(9, 2, 5, 5, feather); box(10, 1, 3, 1, feather_hi)
        box(10, 3, 3, 2, feather_hi); px(12, 3, ink)
        # comb, beak and wattle
        px(10, 0, (184, 43, 39)); px(11, 0, (211, 55, 48)); px(12, 1, (190, 48, 42))
        box(13, 4, 3, 1, (238, 157, 42)); px(15, 4, (255, 207, 80))
        px(12, 6, (192, 42, 39))
        # two feet with toes
        box(5, 10, 1, 2, (208, 139, 43)); box(10, 10, 1, 2, (208, 139, 43))
        px(4, 11, (235, 168, 55)); px(6, 11, (235, 168, 55)); px(9, 11, (235, 168, 55)); px(11, 11, (235, 168, 55))
    elif is_sheep:
        wool_palette = {
            "white": ((252, 252, 250), (234, 234, 230), (192, 196, 204)),
            "light_gray": ((224, 226, 230), (177, 181, 190), (126, 132, 143)),
            "gray": ((157, 162, 170), (112, 118, 128), (75, 80, 91)),
            "black": ((86, 88, 96), (54, 56, 64), (31, 32, 39)),
            "brown": ((168, 119, 78), (126, 82, 52), (83, 52, 36)),
            "pink": ((255, 190, 207), (238, 143, 171), (176, 91, 122)),
            "cyan": ((160, 236, 235), (91, 193, 198), (52, 127, 143)),
            "magenta": ((238, 160, 224), (193, 103, 180), (127, 61, 123)),
            "yellow": ((255, 235, 140), (229, 190, 73), (163, 124, 43)),
        }
        wool_hi, wool_mid, wool_lo = wool_palette.get(animal.get("wool_color", "white"), wool_palette["white"])
        skin_mid, skin_lo = (232, 190, 158), (188, 146, 118)
        for lx, ly in [(3, 8 + (step if step > 0 else 0)), (6, 8 + (-step if -step > 0 else 0)), (9, 8), (11, 8)]:
            box(lx, ly, 2, 3, skin_mid)
            px(lx, ly + 2, skin_lo)
        box(2, 3, 10, 6, wool_mid)
        box(2, 3, 10, 1, wool_hi)
        box(2, 8, 10, 1, wool_lo)
        px(4, 5, wool_hi)
        px(8, 6, wool_hi)
        box(10, 2, 5, 5, skin_mid)
        box(10, 2, 5, 1, wool_hi)
        px(13, 4, (24, 24, 28))
        px(14, 5, skin_lo)
    elif animal["kind"] == "pig":
        variant = animal.get("pig_variant", "pink")
        skin_hi, skin_mid, skin_lo = ((244, 174, 174), (218, 132, 137), (160, 88, 96))
        if variant == "muddy":
            skin_hi, skin_mid, skin_lo = (143, 102, 72), (91, 62, 45), (57, 42, 35)
        box(2, 4, 11, 5, skin_mid)
        box(3, 4, 9, 1, skin_hi)
        box(3, 8, 9, 1, skin_lo)
        for lx, ly in [(3, 8 + (step if step > 0 else 0)), (6, 8 + (-step if -step > 0 else 0)), (9, 8), (11, 8)]:
            box(lx, ly, 2, 3, skin_lo)
        box(10, 2, 5, 5, skin_mid)
        box(10, 2, 5, 1, skin_hi)
        box(12, 4, 3, 2, (226, 117, 127) if variant != "muddy" else (112, 75, 58))
        px(13, 4, (70, 45, 44))
        px(14, 5, (70, 45, 44))
        px(13, 3, (28, 24, 25))
        px(14, 3, (250, 245, 235))
        px(10, 1, skin_lo); px(14, 1, skin_lo)
        if variant == "muddy":
            for gx, gy in [(4, 5), (7, 7), (10, 6), (5, 8)]:
                px(gx, gy, (65, 49, 39))
        elif variant == "crowned":
            # Tiny gold crown: deliberately rare.
            for gx, gy in [(11, 0), (12, 1), (13, 0), (14, 1)]:
                px(gx, gy, (255, 211, 64))
            px(12, 0, (255, 244, 148))
    else:
        body_hi, body_mid, body_lo = (114, 78, 52), (86, 56, 36), (58, 36, 22)
        spot_hi, spot_mid = (248, 246, 240), (224, 220, 212)
        horn_col = (218, 212, 200)
        for lx, ly in [(3, 8 + (step if step > 0 else 0)), (6, 8 + (-step if -step > 0 else 0)), (9, 8), (11, 8)]:
            box(lx, ly, 2, 3, body_mid)
            px(lx, ly + 2, body_lo)
        box(2, 3, 10, 6, body_mid)
        box(2, 3, 10, 1, body_hi)
        box(2, 8, 10, 1, body_lo)
        box(4, 4, 3, 2, spot_mid)
        px(4, 4, spot_hi)
        box(8, 6, 3, 2, spot_mid)
        box(10, 2, 5, 5, body_mid)
        px(10, 1, horn_col)
        px(14, 1, horn_col)
        px(13, 3, (22, 22, 26))
        px(14, 3, (250, 250, 252))
        box(12, 5, 3, 2, spot_mid)

    if animal["kind"] == "chicken":
        # 2x keeps the bird proportional to its 28x26 collision box.
        _finalize_pixel_sprite(s16, surface, ax + (animal["w"] - 32) // 2, ay + animal["h"] - 24, scale=2, flip_x=(dir_sign < 0))
    else:
        _finalize_pixel_sprite(s16, surface, ax + (animal["w"] - 48) // 2, ay + animal["h"] - 36, scale=3, flip_x=(dir_sign < 0))

    name_str = animal.get("name", animal["kind"].title())
    tag_cache = globals().setdefault("_ANIMAL_TAG_CACHE", {})
    tag_pair = tag_cache.get(name_str)
    if tag_pair is None:
        tag_surf = SMALL.render(name_str, True, (255, 255, 255))
        tag_bg = pygame.Surface((tag_surf.get_width() + 8, tag_surf.get_height() + 4), pygame.SRCALPHA)
        tag_bg.fill((18, 20, 26, 165))
        tag_pair = (tag_bg, tag_surf)
        tag_cache[name_str] = tag_pair
    tag_bg, tag_surf = tag_pair
    tx_p = ax + animal["w"] // 2 - tag_bg.get_width() // 2
    ty_p = ay - 18
    surface.blit(tag_bg, (tx_p, ty_p))
    surface.blit(tag_surf, (tx_p + 4, ty_p + 2))


def draw_hostile_sprite(surface, mob, hx, hy):
    """Render humanoid hostiles with the player's proportions and animation; slimes stay unique."""
    flashing = mob.get("hit_flash", 0.0) > 0.0
    kind = mob["kind"]
    w, h = mob["w"], mob["h"]
    dir_sign = -1 if mob.get("dir", 1) < 0 else 1
    anim_t = mob.get("anim_t", 0.0)
    moving = abs(mob.get("walk_vx", 0.0)) > 2.0

    if kind == "spider":
        # Low, broad Minecraft-style spider: segmented abdomen, thorax, head,
        # eight angular legs, and four bright red eyes.
        spr = pygame.Surface((32, 20), pygame.SRCALPHA)
        outline = (25, 22, 23)
        leg_dark = (39, 31, 30)
        leg_mid = (76, 52, 43)
        abdomen = (57, 43, 39)
        abdomen_hi = (112, 75, 60)
        abdomen_lo = (38, 31, 31)
        thorax = (77, 49, 42)
        head = (89, 55, 46)
        # Eight legs, each with a visible knee and pointed foot.
        leg_paths = [
            ((9, 7), (5, 4), (1, 2)), ((9, 9), (5, 10), (1, 14)),
            ((11, 11), (8, 15), (5, 19)), ((13, 12), (12, 16), (11, 19)),
            ((19, 7), (23, 4), (27, 2)), ((19, 9), (23, 10), (27, 14)),
            ((17, 11), (20, 15), (23, 19)), ((15, 12), (16, 16), (17, 19)),
        ]
        for p0, knee, foot in leg_paths:
            pygame.draw.line(spr, outline, p0, foot, 3)
            pygame.draw.line(spr, leg_dark, p0, knee, 2)
            pygame.draw.line(spr, leg_mid, knee, foot, 2)
            pygame.draw.rect(spr, abdomen_hi, (knee[0]-1, knee[1]-1, 2, 2))
        # Stepped square abdomen, thorax and head (no soft oval silhouette).
        pygame.draw.rect(spr, outline, (6, 4, 14, 12))
        pygame.draw.rect(spr, abdomen, (7, 4, 12, 10))
        pygame.draw.rect(spr, abdomen_hi, (9, 5, 8, 3))
        pygame.draw.rect(spr, abdomen_lo, (9, 11, 9, 2))
        pygame.draw.rect(spr, outline, (17, 6, 8, 8))
        pygame.draw.rect(spr, thorax, (18, 6, 6, 7))
        pygame.draw.rect(spr, outline, (22, 6, 7, 7))
        pygame.draw.rect(spr, head, (23, 6, 5, 6))
        pygame.draw.line(spr, abdomen_hi, (19, 7), (23, 7), 1)
        pygame.draw.rect(spr, (130, 88, 69), (8, 8, 5, 2))
        # Four red eyes on the forward-facing head, plus short mandibles.
        for ex, ey in ((24, 7), (27, 7), (24, 9), (27, 9)):
            pygame.draw.rect(spr, (150, 22, 24), (ex, ey, 2, 2))
            spr.set_at((ex, ey), (255, 104, 78))
        pygame.draw.line(spr, outline, (24, 12), (23, 15), 1)
        pygame.draw.line(spr, outline, (27, 12), (28, 15), 1)
        # Pixel highlights keep the abdomen readable against dark caves.
        pygame.draw.line(spr, (145, 99, 75), (10, 6), (15, 5), 1)
        pygame.draw.line(spr, (92, 67, 56), (10, 12), (16, 13), 1)
        scaled = pygame.transform.scale(spr, (max(38, w), max(24, h)))
        if dir_sign < 0:
            scaled = pygame.transform.flip(scaled, True, False)
        surface.blit(scaled, (hx + (w-scaled.get_width())//2, hy + h-scaled.get_height()))

    elif kind == "slime":
        # Square, blocky slime with crisp corners and a flat top/front face.
        s16 = pygame.Surface((16, 14), pygame.SRCALPHA)
        size_level = int(mob.get("slime_size", 1))
        slime_palettes = {
            0: ((76, 137, 101), (145, 194, 146), (43, 91, 67)),
            1: ((70, 124, 91), (132, 184, 135), (39, 82, 61)),
            2: ((57, 105, 81), (116, 166, 121), (31, 70, 53)),
        }
        body_col, hi_col, shade_col = slime_palettes.get(size_level, slime_palettes[1])
        pygame.draw.rect(s16, _tint_hit((27, 57, 40), flashing), (1, 1, 14, 13))
        pygame.draw.rect(s16, _tint_hit(body_col, flashing), (2, 1, 12, 11))
        pygame.draw.rect(s16, _tint_hit(hi_col, flashing), (2, 1, 12, 2))
        pygame.draw.rect(s16, _tint_hit(shade_col, flashing), (12, 3, 2, 9))
        pygame.draw.line(s16, _tint_hit((190, 220, 174), flashing), (3, 3), (10, 3), 1)
        pygame.draw.rect(s16, _tint_hit((24, 34, 29), flashing), (4, 6, 2, 2))
        pygame.draw.rect(s16, _tint_hit((24, 34, 29), flashing), (10, 6, 2, 2))
        pygame.draw.rect(s16, _tint_hit((174, 207, 157), flashing), (4, 6, 1, 1))
        pygame.draw.rect(s16, _tint_hit((174, 207, 157), flashing), (10, 6, 1, 1))
        sprite_scale = max(2, min(4, int(round(min(w / 16.0, h / 14.0)))))
        _finalize_pixel_sprite(s16, surface, hx + (w - 16 * sprite_scale) // 2, hy + h - 14 * sprite_scale, scale=sprite_scale, flip_x=False)
    else:
        # Detailed Minecraft-inspired 16x32 pixel-art Zombie & Skeleton sprites scaled 2x (32x64)
        # with crisp dark outlines, consistent proportions, walking animation, and facing flip.
        s16 = pygame.Surface((16, 32), pygame.SRCALPHA)
        walk = math.sin(anim_t * 1.45) if moving else 0.0
        leg_dx = int(round(walk * 1.5))
        arm_bob = int(round(math.sin(anim_t * 1.45 + 0.8) * 1.0)) if moving else 0
        bob_y = -1 if moving and abs(walk) > 0.72 else 0

        def px(gx, gy, col):
            if 0 <= gx < 16 and 0 <= gy < 32:
                s16.set_at((gx, gy), _tint_hit(col, flashing))

        def box(gx, gy, gw, gh, col):
            for yy in range(gy, gy + gh):
                for xx in range(gx, gx + gw):
                    px(xx, yy, col)

        hy0 = max(1, 1 + bob_y)
        ty0 = hy0 + 8
        ly0 = ty0 + 11

        if kind == "zombie":
            tundra_variant = mob.get("biome") == "snow"
            z_hi = (151, 190, 197) if tundra_variant else (118, 174, 98)
            z_mid = (91, 137, 151) if tundra_variant else (78, 134, 74)
            z_lo = (51, 88, 111) if tundra_variant else (52, 98, 56)
            z_hair = (43, 71, 91) if tundra_variant else (44, 78, 46)
            shirt_hi = (199, 211, 218) if tundra_variant else (68, 162, 168)
            shirt_mid = (116, 139, 157) if tundra_variant else (42, 124, 132)
            shirt_lo = (65, 88, 112) if tundra_variant else (28, 86, 98)
            pants_hi = (94, 112, 135) if tundra_variant else (98, 72, 144)
            pants_mid = (63, 79, 104) if tundra_variant else (72, 50, 114)
            pants_lo = (39, 54, 78) if tundra_variant else (48, 34, 82)
            shoe = (42, 40, 44)

            # Square shaded zombie head
            box(4, hy0, 8, 8, z_mid)
            box(4, hy0, 8, 2, z_hair)
            box(4, hy0 + 2, 8, 1, z_hi)
            box(4, hy0 + 7, 8, 1, z_lo)
            box(4, hy0 + 2, 1, 5, z_lo)
            # Sunken dark eyes & brow + nose/mouth shadow
            box(6, hy0 + 3, 2, 2, (20, 32, 22))
            box(10, hy0 + 3, 2, 2, (20, 32, 22))
            px(7, hy0 + 3, (46, 72, 46))
            px(11, hy0 + 3, (46, 72, 46))
            box(8, hy0 + 5, 2, 1, z_lo)
            box(7, hy0 + 6, 3, 1, (36, 62, 38))

            # Tattered teal tunic torso
            box(4, ty0, 8, 11, shirt_mid)
            box(4, ty0, 8, 1, shirt_hi)
            box(5, ty0 + 2, 3, 4, shirt_hi)
            box(10, ty0 + 2, 2, 7, shirt_lo)
            box(4, ty0 + 9, 8, 2, shirt_lo)
            px(7, ty0 + 8, z_lo)  # small torn tear in shirt

            # Back arm reaching forward (slightly higher)
            box(9, ty0 + 1 + arm_bob, 6, 3, z_lo)
            box(10, ty0 + 1 + arm_bob, 5, 1, z_mid)

            # Articulated legs & boots
            box(4 + leg_dx, ly0, 4, 8, pants_mid)
            box(4 + leg_dx, ly0, 1, 7, pants_hi)
            box(4 + leg_dx, ly0 + 8, 4, 3, shoe)
            box(8 - leg_dx, ly0, 4, 8, pants_lo)
            box(8 - leg_dx, ly0 + 8, 4, 3, shoe)

            # Front outstretched zombie arm with sleeve cuff
            box(6, ty0 + 2 - arm_bob, 3, 3, shirt_hi)
            box(9, ty0 + 2 - arm_bob, 6, 3, z_mid)
            box(9, ty0 + 2 - arm_bob, 6, 1, z_hi)
            box(13, ty0 + 4 - arm_bob, 2, 1, z_lo)
        else:
            tundra_variant = mob.get("biome") == "snow"
            b_hi = (235, 248, 255) if tundra_variant else (246, 244, 232)
            b_mid = (174, 202, 216) if tundra_variant else (214, 210, 194)
            b_lo = (91, 128, 151) if tundra_variant else (148, 144, 132)
            cavity = (30, 45, 60) if tundra_variant else (42, 40, 44)

            # Square skull with hollow sockets, nose cavity, and jaw line
            box(4, hy0, 8, 8, b_mid)
            box(4, hy0, 8, 2, b_hi)
            box(4, hy0 + 7, 8, 1, b_lo)
            box(5, hy0 + 3, 2, 2, cavity)
            box(9, hy0 + 3, 2, 2, cavity)
            px(7, hy0 + 5, cavity)
            px(8, hy0 + 5, cavity)
            box(5, hy0 + 6, 6, 1, cavity)
            px(6, hy0 + 6, b_mid)
            px(9, hy0 + 6, b_mid)
            # Brow ridge, cheek plates and separated square teeth give the skull
            # a cleaner Minecraft skeleton silhouette instead of a flat mask.
            box(5, hy0 + 2, 2, 1, b_lo)
            box(9, hy0 + 2, 2, 1, b_lo)
            box(4, hy0 + 5, 1, 2, b_hi)
            box(11, hy0 + 5, 1, 2, b_hi)
            for tooth_x in (6, 8, 10):
                px(tooth_x, hy0 + 7, b_hi)

            # Spine and ribcage over hollow torso
            box(5, ty0, 6, 10, cavity)
            box(7, ty0, 2, 11, b_lo)
            for ry in (ty0 + 1, ty0 + 3, ty0 + 5, ty0 + 7):
                box(4, ry, 8, 1, b_hi)
                px(4, ry, b_lo)
                px(11, ry, b_lo)
            # Pelvis
            box(5, ty0 + 9, 6, 2, b_mid)
            box(5, ty0 + 9, 6, 1, b_hi)

            # Slim bone arms aimed toward bow
            box(9, ty0 + 1 + arm_bob, 5, 2, b_lo)
            box(6, ty0 + 2, 2, 2, b_hi)
            box(8, ty0 + 2 - arm_bob, 6, 2, b_mid)
            box(8, ty0 + 2 - arm_bob, 6, 1, b_hi)

            # Slim articulated bone legs & feet
            box(5 + leg_dx, ly0, 2, 9, b_mid)
            px(5 + leg_dx, ly0, b_hi)
            box(4 + leg_dx, ly0 + 9, 3, 2, b_lo)
            box(9 - leg_dx, ly0, 2, 9, b_lo)
            box(9 - leg_dx, ly0 + 9, 3, 2, b_lo)

        _finalize_pixel_sprite(s16, surface, hx + (w - 32) // 2, hy + h - 64, scale=2, flip_x=(dir_sign < 0))
        if kind == "skeleton":
            # A leather back harness and arrow quiver make archery part of the
            # skeleton's silhouette, with fletched arrows visibly carried.
            back_x = hx + w // 2 - dir_sign * 11
            back_y = hy + 24
            tundra_archer = mob.get("biome") == "snow"
            harness_dark = (37, 55, 68) if tundra_archer else (48, 35, 27)
            quiver_dark = (49, 76, 93) if tundra_archer else (65, 43, 27)
            quiver_mid = (91, 133, 153) if tundra_archer else (126, 83, 43)
            arrow_col = (221, 239, 249) if tundra_archer else (225, 224, 207)
            fletch_col = (116, 184, 211) if tundra_archer else (170, 42, 35)
            pygame.draw.line(surface, harness_dark, (back_x - 3, back_y - 10),
                             (back_x + 5, back_y + 15), 4)
            pygame.draw.rect(surface, quiver_dark, (back_x - 5, back_y - 5, 7, 19))
            pygame.draw.rect(surface, quiver_mid, (back_x - 4, back_y - 4, 5, 16))
            pygame.draw.line(surface, arrow_col, (back_x - 3, back_y - 11),
                             (back_x - 3, back_y + 3), 2)
            pygame.draw.line(surface, arrow_col, (back_x - 1, back_y - 12),
                             (back_x - 1, back_y + 2), 2)
            pygame.draw.line(surface, fletch_col, (back_x - 4, back_y - 12),
                             (back_x - 2, back_y - 9), 2)
            # Bow is brought in toward the forward hand; draw a nocked arrow
            # along the line of aim so it reads as a weapon being used.
            bow_cx = hx + w // 2 + dir_sign * 5
            bow_cy = hy + 35 + int(math.sin(anim_t) * 1.0 if moving else 0)
            _draw_bow_overlay(surface, bow_cx, bow_cy, dir_sign,
                              max(0.35, mob.get("bow_draw", 0.5)))
            arrow_y = bow_cy
            arrow_x1 = bow_cx + dir_sign * 2
            arrow_x2 = bow_cx + dir_sign * 17
            pygame.draw.line(surface, (220, 211, 184), (arrow_x1, arrow_y),
                             (arrow_x2, arrow_y), 2)
            pygame.draw.polygon(surface, (194, 198, 202), [
                (arrow_x2 + dir_sign * 4, arrow_y),
                (arrow_x2, arrow_y - 2), (arrow_x2, arrow_y + 2)])

    if mob.get("burn_flash", 0.0) > 0.0:
        # Multi-frame animated pixel-art fire overlay covering the burning mob without distorting its sprite.
        tick = pygame.time.get_ticks() // 90
        flame_cols = [
            (236, 74, 24),
            (255, 138, 30),
            (255, 224, 92),
        ]
        f_w = max(24, w + 6)
        f_x = hx + w // 2 - f_w // 2
        f_bot = hy + h
        for col_i in range(0, f_w, 4):
            phase = (tick + col_i // 4) % 4
            flame_h = 16 + ((phase * 7 + col_i * 3) % 18)
            base_y = f_bot - flame_h
            # Outer red-orange tongue
            pygame.draw.rect(surface, flame_cols[0], (f_x + col_i, base_y, 4, flame_h))
            # Mid bright-orange flame
            mid_h = max(6, flame_h - 5)
            pygame.draw.rect(surface, flame_cols[1], (f_x + col_i + 1, f_bot - mid_h, 3, mid_h))
            # Inner bright-yellow core
            core_h = max(3, flame_h // 2 - 2)
            pygame.draw.rect(surface, flame_cols[2], (f_x + col_i + 1, f_bot - core_h, 2, core_h))
        # Upper shoulder/head licking sparks
        for sp_i in range(3):
            sx = f_x + 4 + ((sp_i * 9 + tick * 3) % max(8, f_w - 8))
            sy = hy + 6 + ((sp_i * 11 + (tick % 3) * 4) % max(10, h // 2))
            pygame.draw.rect(surface, (255, 152, 34), (sx, sy, 4, 6))
            pygame.draw.rect(surface, (255, 238, 124), (sx + 1, sy + 2, 2, 3))

    if mob["hp"] < mob["max_hp"]:
        bw = max(24, w)
        bx = hx + w // 2 - bw // 2
        by = hy - 8
        pygame.draw.rect(surface, (20, 20, 24), (bx - 1, by - 1, bw + 2, 6))
        pygame.draw.rect(surface, (215, 55, 55), (bx, by, int(bw * max(0.0, mob["hp"] / mob["max_hp"])), 4))


def draw_player(surface):
    px, py = round(player.x - camera_x), round(player.y - camera_y)
    moving = abs(player_vel_x) > 5
    swing_t = arm_swing_timer
    swing_k = arm_swing_kind
    if mining_target is not None and pygame.mouse.get_pressed()[0]:
        swing_t = max(swing_t, 0.28)
        swing_k = "mine"
    held_item = HOTBAR[selected_slot] if 0 <= selected_slot < len(HOTBAR) else None
    if held_item is None:
        held_item = get_equipped_gear_by_kind("sword") or get_equipped_gear_by_kind("bow")
    off_item = get_offhand_item()
    _render_heroic_avatar_sprite(
        surface, px, py, facing, player_anim_time, moving, on_ground, player_vel_y,
        swing_t, swing_k, held_item, off_item=off_item, scale=1.0,
    )


_HOUSE_FACADE_CACHE = {}



def _house_block_palette(style):
    if style == "stone":
        return {"frame": COBBLESTONE, "wall": STONE_BRICK, "roof": STONE_BRICK, "wallpaper": STONE_WALL}
    if style == "sand":
        return {"frame": SANDSTONE, "wall": SANDSTONE, "roof": SANDSTONE, "wallpaper": STONE_WALL}
    return {"frame": WOOD, "wall": PLANKS, "roof": SPRUCE_PLANKS, "wallpaper": WOOD_WALL}


def _stamp_house_blocks_into(grid_ref, tree_ref, back_ref, facade, surface_ref=None, clear_old=True):
    """Stamp a complete house from ordinary Everdeep block IDs, not a painted facade sprite."""
    if not isinstance(facade, dict):
        return False
    cx = int(facade.get("door_x", -1))
    door_y = int(facade.get("door_y", -1))
    base_y = int(facade.get("base_y", door_y + 1))
    level = max(0, min(2, int(facade.get("level", 0) or 0)))
    if not (0 <= cx < WORLD_W and 8 <= base_y < WORLD_H - 1):
        return False
    if clear_old:
        for entry in facade.get("block_tiles", []):
            if isinstance(entry, (list, tuple)) and len(entry) == 3:
                x, y, old_block = entry
                if in_bounds(int(x), int(y)):
                    oy, ox, ob = int(y), int(x), int(old_block)
                    if tree_ref[oy][ox] == ob:
                        tree_ref[oy][ox] = AIR
                    if grid_ref[oy][ox] == ob:
                        grid_ref[oy][ox] = AIR
        for entry in facade.get("wall_tiles", []):
            if isinstance(entry, (list, tuple)) and len(entry) == 3:
                x, y, old_block = entry
                if in_bounds(int(x), int(y)) and back_ref[int(y)][int(x)] == int(old_block):
                    back_ref[int(y)][int(x)] = AIR

    mats = _house_block_palette(str(facade.get("style", "wood")))
    half = 3 + level
    left, right = cx - half, cx + half
    if left < 1 or right >= WORLD_W - 1:
        return False
    block_tiles, wall_tiles = [], []

    def put_block(x, y, block):
        if not in_bounds(x, y):
            return
        # Structure masonry is scenery-layer blockwork: it renders behind the
        # player and never becomes a collision wall in the traversable world.
        tree_ref[y][x] = block
        block_tiles.append([x, y, block])

    def put_wall(x, y, block):
        if not in_bounds(x, y):
            return
        back_ref[y][x] = block
        wall_tiles.append([x, y, block])

    # Level the footprint with a visible block foundation without replacing
    # the natural topsoil on the highest part of the site.
    for x in range(left, right + 1):
        if grid_ref[base_y][x] == AIR:
            put_block(x, base_y, mats["frame"])

    # A stepped, block-built roof: every pixel on the exterior comes from a real tile.
    for x in range(cx - 1, cx + 2):
        put_block(x, base_y - 7, mats["roof"])
    for x in range(cx - max(2, half - 1), cx + max(2, half - 1) + 1):
        if not facade.get("repaired", False) and x == cx + 1:
            continue
        put_block(x, base_y - 6, mats["roof"])
    for x in range(left - 1, right + 2):
        put_block(x, base_y - 5, mats["roof"])

    # Framed walls, glass windows and a real one-tile doorway anchor.
    door_tile_y = base_y - 1
    for y in range(base_y - 4, base_y):
        for x in range(left, right + 1):
            if x == cx and y == door_tile_y:
                put_wall(x, y, mats["wallpaper"])
                continue
            if y == base_y - 3 and x in (cx - 2, cx + 2):
                block = GLASS
            elif not facade.get("repaired", False) and y == base_y - 2 and x == left + 1:
                block = WOOD if facade.get("style", "wood") == "wood" else COBBLESTONE if facade.get("style") == "stone" else SAND
            elif x in (left, right) or y == base_y - 1:
                block = mats["frame"]
            else:
                block = mats["wall"]
            put_block(x, y, block)
            put_wall(x, y, mats["wallpaper"])

    # The adjacent frame blocks form a flush, one-tile-wide door surround.
    if tree_ref[door_y][cx] not in (DOOR_OPEN, DOOR_CLOSED):
        tree_ref[door_y][cx] = DOOR_CLOSED
    facade["base_y"] = base_y
    facade["block_house"] = True
    facade["block_tiles"] = block_tiles
    facade["wall_tiles"] = wall_tiles
    return True


def _make_house_facade_sprite(style="wood", level=0, repaired=False, door_open=False):
    """Build a crisp, block-aligned side-view house facade in the game's pixel-art style."""
    level = max(0, min(2, int(level)))
    key = (style, level, bool(repaired), bool(door_open))
    cached = _HOUSE_FACADE_CACHE.get(key)
    if cached is not None:
        return cached

    tile = TILE
    half = 4 + level
    width_tiles = half * 2 + 1
    width, height = width_tiles * tile, 10 * tile
    surf = pygame.Surface((width, height), pygame.SRCALPHA)
    cx = half * tile

    palettes = {
        "wood": {
            "roof": (54, 65, 73), "roof_hi": (91, 105, 108), "roof_dark": (35, 43, 49),
            "wall": (190, 169, 132), "wall_hi": (218, 198, 157), "wall_shadow": (145, 119, 88),
            "beam": (79, 54, 39), "beam_hi": (126, 88, 57), "stone": (92, 83, 72),
            "door": (103, 62, 39), "door_hi": (153, 99, 58), "glass": (83, 145, 163),
            "glow": (255, 205, 112), "accent": (157, 77, 54),
        },
        "sand": {
            "roof": (151, 83, 51), "roof_hi": (195, 119, 70), "roof_dark": (100, 55, 42),
            "wall": (211, 181, 128), "wall_hi": (232, 207, 157), "wall_shadow": (169, 137, 92),
            "beam": (111, 74, 48), "beam_hi": (159, 109, 64), "stone": (126, 104, 77),
            "door": (100, 64, 42), "door_hi": (151, 103, 61), "glass": (61, 133, 137),
            "glow": (255, 211, 128), "accent": (63, 127, 130),
        },
        "stone": {
            "roof": (62, 69, 74), "roof_hi": (111, 119, 119), "roof_dark": (37, 42, 47),
            "wall": (142, 143, 132), "wall_hi": (183, 180, 160), "wall_shadow": (100, 103, 96),
            "beam": (67, 67, 61), "beam_hi": (113, 111, 94), "stone": (80, 84, 81),
            "door": (78, 58, 45), "door_hi": (128, 92, 60), "glass": (78, 143, 157),
            "glow": (255, 207, 122), "accent": (113, 130, 113),
        },
    }
    c = palettes.get(style, palettes["wood"])
    def rect(col, x, y, w, h, border=0, border_col=None):
        pygame.draw.rect(surf, col, (int(x), int(y), int(w), int(h)))
        if border and border_col:
            pygame.draw.rect(surf, border_col, (int(x), int(y), int(w), int(h)), border)

    # Grounded shadow and stone foundation: the facade sits directly on the terrain line.
    rect((18, 20, 21, 105), tile // 2, 9 * tile - 3, width - tile, 12)
    rect((54, 51, 45), tile, 8 * tile - 5, width - 2 * tile, tile + 5)
    for xx in range(tile + 2, width - tile, 18):
        rect((111, 104, 88), xx, 8 * tile + 3, 10, 3)
        rect((34, 36, 35), xx + 8, 8 * tile + 10, 2, 5)

    # Main plaster / adobe wall mass, with subtle per-block color variation.
    body = pygame.Rect(tile, 3 * tile + 2, width - 2 * tile, 6 * tile - 2)
    rect(c["wall_shadow"], body.x, body.y, body.w, body.h)
    rect(c["wall"], body.x + 3, body.y + 2, body.w - 6, body.h - 5)
    for row in range(4, 9):
        yy = row * tile
        for col in range(1, width_tiles - 1):
            xx = col * tile
            shade = c["wall_hi"] if (row + col * 3) % 5 in (0, 1) else c["wall"]
            rect(shade, xx + 2, yy + 2, tile - 4, tile - 4)
            if (row * 7 + col * 11) % 4 == 0:
                rect(c["wall_shadow"], xx + 7, yy + 11, 3, 2)
                rect(c["wall_hi"], xx + 10, yy + 10, 4, 2)

    # Roof silhouette: broad eaves, a steep readable pitch and layered shingle courses.
    roof_pts = [(cx, tile), (width - 2, 3 * tile + 5), (width - 2, 3 * tile + 15),
                (2, 3 * tile + 15), (2, 3 * tile + 5)]
    pygame.draw.polygon(surf, c["roof_dark"], roof_pts)
    roof_inner = [(cx, tile + 7), (width - 9, 3 * tile + 2), (9, 3 * tile + 2)]
    pygame.draw.polygon(surf, c["roof"], roof_inner)
    pygame.draw.line(surf, c["roof_hi"], (cx, tile + 8), (width - 12, 3 * tile), 3)
    pygame.draw.line(surf, c["roof_hi"], (cx, tile + 8), (12, 3 * tile), 3)
    # Staggered shingle seams follow the roof slope rather than looking like flat rectangles.
    for row in range(4):
        yy = tile + 18 + row * 17
        span = int((yy - tile) * 0.72)
        left = max(5, cx - span)
        right = min(width - 5, cx + span)
        pygame.draw.line(surf, c["roof_dark"], (left, yy), (right, yy), 2)
        for xx in range(left + (row % 2) * 13, right, 27):
            pygame.draw.line(surf, c["roof_hi"], (xx, yy - 7), (xx - 3, yy + 5), 2)
    # Fascia and eave brackets.
    rect(c["beam"], 0, 3 * tile + 8, width, 8)
    rect(c["beam_hi"], 0, 3 * tile + 8, width, 2)
    for xx in range(12, width - 8, tile):
        pygame.draw.polygon(surf, c["beam"], ((xx, 3 * tile + 16), (xx + 11, 3 * tile + 16), (xx + 6, 3 * tile + 25)))

    # Gable face with timber framing and a small attic vent.
    gable = [(cx, tile + 14), (cx - tile + 4, 3 * tile + 5), (cx + tile - 4, 3 * tile + 5)]
    pygame.draw.polygon(surf, c["wall_hi"], gable)
    pygame.draw.line(surf, c["beam"], (cx, tile + 17), (cx, 3 * tile + 3), 5)
    pygame.draw.line(surf, c["beam"], (cx - 22, 2 * tile + 15), (cx, 3 * tile + 2), 4)
    pygame.draw.line(surf, c["beam"], (cx + 22, 2 * tile + 15), (cx, 3 * tile + 2), 4)
    rect(c["beam"], cx - 8, 2 * tile + 3, 16, 9)
    rect(c["glass"], cx - 4, 2 * tile + 5, 8, 5)

    # Chimney, offset from the ridge, with cap and warm brick detail.
    chimney_x = width - 2 * tile - 5
    rect(c["stone"], chimney_x, 5, 22, 2 * tile + 8)
    rect(c["wall_hi"], chimney_x + 4, 10, 14, 2 * tile)
    rect(c["beam"], chimney_x - 4, 3, 30, 8)
    for yy in (22, 43, 64):
        pygame.draw.line(surf, c["wall_shadow"], (chimney_x + 4, yy), (chimney_x + 18, yy), 2)
    rect((42, 42, 40), chimney_x + 5, 15, 12, 7)

    # Wall posts, cross-beams and baseboard give the walls a deliberate timber-frame rhythm.
    rect(c["beam"], tile, 3 * tile + 14, 8, 6 * tile - 14)
    rect(c["beam"], width - tile - 8, 3 * tile + 14, 8, 6 * tile - 14)
    rect(c["beam_hi"], tile + 2, 3 * tile + 17, 2, 6 * tile - 20)
    rect(c["beam_hi"], width - tile - 6, 3 * tile + 17, 2, 6 * tile - 20)
    rect(c["beam"], tile, 7 * tile + 19, width - 2 * tile, 7)
    rect(c["beam_hi"], tile, 7 * tile + 19, width - 2 * tile, 2)

    # Windows: deep recess, thick frame, cross mullions, shutters and flower boxes.
    window_cols = [2, width_tiles - 3]
    if level >= 1:
        window_cols.insert(1, width_tiles // 2 + 2)
    for wc in window_cols:
        wx, wy = wc * tile + 4, 5 * tile + 2
        rect((42, 43, 41), wx - 4, wy - 4, 26, 30)
        rect(c["beam"], wx - 2, wy - 2, 22, 26)
        rect(c["glass"], wx + 2, wy + 2, 14, 18)
        rect((139, 190, 190), wx + 4, wy + 4, 4, 5)
        rect(c["beam_hi"], wx + 9, wy + 2, 2, 18)
        rect(c["beam_hi"], wx + 2, wy + 10, 14, 2)
        # shutters sit just outside the glass and match the house's woodwork.
        rect(c["beam"], wx - 9, wy + 1, 6, 20)
        rect(c["beam"], wx + 20, wy + 1, 6, 20)
        rect(c["beam_hi"], wx - 8, wy + 5, 4, 2)
        rect(c["beam_hi"], wx + 21, wy + 5, 4, 2)
        rect(c["beam"], wx - 7, wy + 25, 32, 5)
        rect(c["accent"], wx - 3, wy + 20, 24, 5)
        for fx in range(wx - 1, wx + 19, 6):
            pygame.draw.circle(surf, (77, 128, 76), (fx, wy + 18), 3)
            pygame.draw.circle(surf, (225, 157, 105), (fx + 2, wy + 17), 2)

    # Door occupies exactly one 32x32 world tile; its frame is flush with the wall course.
    door_x, door_y = cx - tile // 2, 9 * tile
    rect(c["beam"], door_x, door_y, tile, tile)
    if door_open:
        rect((28, 27, 25), door_x, door_y, tile, tile)
        pygame.draw.polygon(surf, c["door"], ((door_x + 2, door_y + 2), (door_x + 25, door_y + 5),
                                              (door_x + 25, door_y + 29), (door_x + 2, door_y + 29)))
        pygame.draw.line(surf, c["door_hi"], (door_x + 5, door_y + 5), (door_x + 22, door_y + 7), 2)
    else:
        rect(c["door"], door_x, door_y, tile, tile)
        rect(c["door_hi"], door_x + 4, door_y + 4, tile - 8, tile - 8, 2, c["beam"])
        rect(c["beam"], door_x + 8, door_y + 8, 16, 12)
        rect(c["door_hi"], door_x + 10, door_y + 10, 12, 8)
        rect(c["beam"], door_x + 5, door_y + 25, 22, 3)
        pygame.draw.circle(surf, (231, 190, 91), (door_x + 25, door_y + 17), 2)
    # Lantern hangs above the lintel, not over the door hitbox.
    rect(c["beam"], cx - 2, 8 * tile - 13, 4, 9)
    rect((49, 48, 40), cx - 9, 8 * tile - 8, 18, 14)
    rect(c["glow"], cx - 5, 8 * tile - 5, 10, 8)
    pygame.draw.line(surf, (255, 238, 174), (cx - 3, 8 * tile - 4), (cx + 3, 8 * tile - 4), 1)

    # Roof wear and small repairs tell a story without making the structure look unfinished.
    if not repaired:
        pygame.draw.line(surf, c["roof_dark"], (cx + 34, 2 * tile + 5), (cx + 42, 2 * tile + 16), 3)
        rect((105, 79, 55), cx - 2 * tile, 7 * tile + 5, 11, 5)
        rect((90, 70, 52), cx + tile + 8, 6 * tile + 23, 8, 4)
        # One modest boarded pane, leaving the house inviting rather than derelict.
        if style == "wood":
            pygame.draw.line(surf, c["beam"], (2 * tile + 7, 5 * tile + 4), (2 * tile + 23, 5 * tile + 23), 3)
    else:
        # Repaired houses gain a tidy ridge cap and brighter, warmer windows.
        rect(c["roof_hi"], cx - 5, tile + 3, 10, 4)
        for wc in window_cols:
            wx = wc * tile + 4
            rect((178, 193, 151), wx + 2, 5 * tile + 4, 14, 18)

    # Expansion bays read as intentional wings rather than stretching a flat wall.
    if level >= 1:
        for side in (-1, 1):
            bx = (1 if side < 0 else width_tiles - 3) * tile
            rect(c["wall_shadow"], bx, 6 * tile, tile * 2, 2 * tile)
            rect(c["wall"], bx + 3, 6 * tile + 3, tile * 2 - 6, 2 * tile - 6)
            rect(c["beam"], bx, 6 * tile, 5, 2 * tile)
            rect(c["beam"], bx + tile * 2 - 5, 6 * tile, 5, 2 * tile)
            pygame.draw.line(surf, c["beam_hi"], (bx + 5, 6 * tile + 7), (bx + tile * 2 - 5, 6 * tile + 7), 2)
    if level >= 2:
        # A small dormer breaks up the long roofline on the fully expanded home.
        dx = cx + tile * 2
        pygame.draw.polygon(surf, c["roof_dark"], ((dx, 2 * tile + 8), (dx + 25, tile + 14), (dx + 50, 2 * tile + 8)))
        rect(c["wall"], dx + 7, 2 * tile + 8, 36, 20)
        rect(c["glass"], dx + 17, 2 * tile + 11, 16, 13)
        rect(c["beam"], dx + 5, 2 * tile + 26, 40, 4)

    if len(_HOUSE_FACADE_CACHE) > 18:
        _HOUSE_FACADE_CACHE.clear()
    _HOUSE_FACADE_CACHE[key] = surf
    return surf


def draw_house_facades(camera_x, camera_y, view_w, view_h):
    """Composite detailed house artwork over the scenery-layer door anchors."""
    for facade in generated_facades:
        try:
            if facade.get("block_house"):
                continue
            door_x = int(facade.get("door_x", -1))
            door_y = int(facade.get("door_y", -1))
            if not in_bounds(door_x, door_y):
                continue
            level = max(0, min(2, int(facade.get("level", 0))))
            half = 4 + level
            left_px = door_x * TILE - half * TILE - round(camera_x)
            top_px = (door_y - 9) * TILE - round(camera_y)
            sprite_w, sprite_h = (9 + level * 2) * TILE, 10 * TILE
            if left_px > view_w or left_px + sprite_w < 0 or top_px > view_h or top_px + sprite_h < 0:
                continue
            door_open = tree_layer[door_y][door_x] == DOOR_OPEN
            sprite = _make_house_facade_sprite(
                facade.get("style", "wood"), level,
                bool(facade.get("repaired", False)), door_open,
            )
            screen.blit(sprite, (left_px, top_px))
        except (TypeError, ValueError, IndexError):
            continue


def draw_world():
    daylight = 1.0 if not settings.get("day_cycle", True) else (math.sin(world_time * math.tau - math.pi / 2) + 1) / 2
    p_tx = max(0, min(WORLD_W - 1, int(player.centerx // TILE)))
    p_biome = biome_map[p_tx] if p_tx < len(biome_map) else "plains"

    if p_biome == "desert":
        sky_top = (
            int(218 * daylight + 26 * (1 - daylight)),
            int(176 * daylight + 22 * (1 - daylight)),
            int(104 * daylight + 36 * (1 - daylight)),
        )
        sky_bot = (
            int(244 * daylight + 44 * (1 - daylight)),
            int(214 * daylight + 36 * (1 - daylight)),
            int(148 * daylight + 52 * (1 - daylight)),
        )
    elif p_biome == "snow":
        sky_top = (
            int(156 * daylight + 22 * (1 - daylight)),
            int(192 * daylight + 26 * (1 - daylight)),
            int(232 * daylight + 44 * (1 - daylight)),
        )
        sky_bot = (
            int(214 * daylight + 38 * (1 - daylight)),
            int(232 * daylight + 44 * (1 - daylight)),
            int(248 * daylight + 62 * (1 - daylight)),
        )
    elif p_biome == "forest":
        sky_top = (
            int(112 * daylight + 20 * (1 - daylight)),
            int(174 * daylight + 24 * (1 - daylight)),
            int(224 * daylight + 40 * (1 - daylight)),
        )
        sky_bot = (
            int(184 * daylight + 34 * (1 - daylight)),
            int(222 * daylight + 42 * (1 - daylight)),
            int(212 * daylight + 54 * (1 - daylight)),
        )
    else:
        sky_top = (
            int(118 * daylight + 22 * (1 - daylight)),
            int(178 * daylight + 24 * (1 - daylight)),
            int(236 * daylight + 42 * (1 - daylight)),
        )
        sky_bot = (
            int(192 * daylight + 36 * (1 - daylight)),
            int(226 * daylight + 44 * (1 - daylight)),
            int(248 * daylight + 62 * (1 - daylight)),
        )

    # Blend neighboring biome skies across a short transition band.
    sky_palette = {
        "plains": ((118, 178, 236), (192, 226, 248)),
        "forest": ((112, 174, 224), (184, 222, 212)),
        "desert": ((218, 176, 104), (244, 214, 148)),
        "snow": ((156, 192, 232), (214, 232, 248)),
    }
    for boundary, left_name, right_name in ((42, "plains", "forest"),
                                              (86, "forest", "desert"),
                                              (132, "desert", "snow")):
        if boundary - 7 <= p_tx <= boundary + 7:
            blend = max(0.0, min(1.0, (p_tx - (boundary - 7)) / 14.0))
            l_top, l_bot = sky_palette[left_name]
            r_top, r_bot = sky_palette[right_name]
            def _blend_sky(a, b):
                return tuple(int(a[i] * (1.0 - blend) + b[i] * blend) for i in range(3))
            sky_top = _blend_sky(l_top, r_top)
            sky_bot = _blend_sky(l_bot, r_bot)
            break

    if weather_state == "storm":
        sky_top = (int(sky_top[0] * 0.58), int(sky_top[1] * 0.60), int(sky_top[2] * 0.66))
        sky_bot = (int(sky_bot[0] * 0.64), int(sky_bot[1] * 0.66), int(sky_bot[2] * 0.70))
    elif weather_state == "rain":
        sky_top = (int(sky_top[0] * 0.76), int(sky_top[1] * 0.78), int(sky_top[2] * 0.82))
        sky_bot = (int(sky_bot[0] * 0.80), int(sky_bot[1] * 0.82), int(sky_bot[2] * 0.85))

    # draw_world runs on the zoom-adjusted scene surface, not the full display.
    view_w, view_h = screen.get_size()
    surface_y = surface_map[p_tx] * TILE - camera_y if surface_map else int(view_h * 0.62)

    # Terraria-inspired layered sky: warm gradient, distant mountain silhouettes,
    # nearer rolling hills and biome-specific foreground treelines. Every land
    # layer is anchored to the actual surface line instead of floating overhead.
    sky_palettes = {
        "plains": ((76, 139, 205), (177, 211, 230)),
        "forest": ((66, 123, 160), (156, 195, 183)),
        "desert": ((190, 128, 76), (238, 190, 124)),
        "snow": ((91, 139, 187), (190, 215, 233)),
    }
    top_col, bottom_col = sky_palettes.get(p_biome, sky_palettes["plains"])
    night_mix = max(0.0, min(1.0, 1.0 - daylight))
    if weather_state in ("rain", "storm"):
        weather_mix = 0.22 if weather_state == "rain" else 0.42
    else:
        weather_mix = 0.0
    night_col = (13, 22, 43)
    for yy in range(view_h):
        t = yy / max(1, view_h - 1)
        base = tuple(int(top_col[i] * (1-t) + bottom_col[i] * t) for i in range(3))
        col = tuple(int(base[i] * (1-night_mix) + night_col[i] * night_mix) for i in range(3))
        col = tuple(int(col[i] * (1-weather_mix) + (74, 86, 103)[i] * weather_mix) for i in range(3))
        pygame.draw.line(screen, col, (0, yy), (view_w, yy))

    # Static Terraria-style backdrop: scenery is locked to the viewport.
    # No drifting clouds, camera parallax, or independently scrolling ridges.
    cel_x = int(view_w * 0.82)
    cel_y = int(min(max(76, view_h * 0.19), max(76, surface_y - 72)))
    if daylight > 0.35:
        pygame.draw.circle(screen, (255, 240, 177), (cel_x, cel_y), 20)
        pygame.draw.circle(screen, (255, 222, 126), (cel_x, cel_y), 14)
    else:
        pygame.draw.circle(screen, (224, 235, 250), (cel_x, cel_y), 14)
        pygame.draw.circle(screen, (170, 190, 222), (cel_x + 4, cel_y - 2), 11)
        for sx, sy in ((42,34),(126,68),(208,24),(294,54),(382,36),(486,79),(574,27),(672,60),(778,31),(884,72)):
            if sy < surface_y - 35:
                pygame.draw.rect(screen, (215,228,245), (sx % max(1,view_w), sy, 2, 2))

    cloud_shadow = (173,191,205) if daylight > 0.35 else (55,68,91)
    cloud_hi = (245,248,246) if daylight > 0.35 else (123,141,169)
    for cx, cy, cw in ((72,76,92),(300,112,116),(575,65,84),(790,126,102)):
        if cy < surface_y - 50:
            pygame.draw.rect(screen, cloud_shadow, (cx+5,cy+9,cw,7))
            pygame.draw.rect(screen, cloud_hi, (cx+13,cy,cw-28,11))
            pygame.draw.rect(screen, cloud_hi, (cx+25,cy-5,24,8))
    # A second, softer cloud bank and tiny pixel glints give the sky more depth.
    cloud_far = (211, 225, 232) if daylight > 0.35 else (70, 83, 108)
    for cx, cy, cw in ((160, 164, 72), (452, 91, 66), (690, 178, 88)):
        if cy < surface_y - 65:
            pygame.draw.rect(screen, cloud_far, (cx, cy, cw, 5))
            pygame.draw.rect(screen, cloud_far, (cx + 12, cy - 4, cw - 27, 5))
    if daylight > 0.52 and p_biome in ("plains", "forest"):
        # Sunlit atmospheric motes, fixed in the scene to avoid unwanted drift.
        for sx, sy in ((116, 204), (263, 146), (524, 188), (738, 220), (858, 154)):
            if sy < surface_y - 25:
                pygame.draw.rect(screen, (248, 236, 184), (sx % max(1, view_w), sy, 2, 2))
    if p_biome == "snow" and daylight < 0.22 and weather_state == "clear":
        # Subtle aurora bands: three smooth, low-contrast ribbons in the night sky.
        for band in range(3):
            pts = []
            for sx in range(0, view_w + 24, 24):
                wave = math.sin(sx * 0.012 + world_time * math.tau * 2.0 + band * 1.7)
                sy = 74 + band * 27 + int(wave * (10 + band * 2))
                pts.append((sx, sy))
            col = ((72, 150, 145), (91, 133, 174), (112, 151, 165))[band]
            pygame.draw.lines(screen, col, False, pts, 2)

    haze_y = int(max(0, min(view_h, surface_y)) - 18)
    if 0 <= haze_y < view_h:
        haze = _cached_render_surface("horizon_haze", (view_w, 22), pygame.SRCALPHA)
        haze.fill((210, 225, 230, 28 if daylight > 0.35 else 16))
        screen.blit(haze, (0, haze_y))

    # Once the camera descends underground, replace the empty sky below the
    # terrain horizon with a deep, layered cave atmosphere. Terrain and wall
    # tiles still render over this backdrop in the normal world pass.
    cave_top = max(0, int(surface_y + 12))
    if cave_top < view_h:
        cave_h = view_h - cave_top
        cave_bg = _cached_render_surface("cave_backdrop", (view_w, cave_h))
        # The gradient is static for a given viewport size; generate it only
        # when the cached surface is first created (tracked by a small key set).
        cave_key = (view_w, cave_h)
        if cave_key not in _CAVE_BACKDROP_READY:
            for cy in range(cave_h):
                f = cy / max(1, cave_h - 1)
                c = (int(28 - 10*f), int(34 - 12*f), int(48 - 13*f))
                pygame.draw.line(cave_bg, c, (0, cy), (view_w, cy))
            _CAVE_BACKDROP_READY.add(cave_key)
        screen.blit(cave_bg, (0, cave_top))
        for idx in range(-1, view_w // 190 + 3):
            bx = idx * 190
            peak = cave_top + 36 + int(15 * math.sin(idx * 1.41))
            pygame.draw.polygon(screen, (24, 30, 42),
                                ((bx-24, cave_top+142), (bx+70, peak), (bx+176, cave_top+142)))
            pygame.draw.line(screen, (50, 60, 76), (bx+70, peak), (bx+54, peak+28), 2)
            # Stalactite silhouettes hang from the upper cave ceiling.
            for ox, length in ((25, 13), (112, 20), (153, 10)):
                sx = bx + ox
                pygame.draw.polygon(screen, (31, 38, 52),
                                    ((sx-5, cave_top), (sx+5, cave_top), (sx, cave_top+length)))

    far_base = int(max(0, min(view_h, surface_y)) - 74)
    mid_base = int(max(0, min(view_h, surface_y)) - 27)
    far_colors = {
        "plains": ((105,143,158),(77,117,111)),
        "forest": ((76,117,119),(49,91,78)),
        "desert": ((191,143,99),(155,103,72)),
        "snow": ((137,166,192),(94,127,157)),
    }
    far_col, mid_col = far_colors.get(p_biome, far_colors["plains"])
    for idx in range(-2, view_w // 220 + 4):
        bx = idx * 220
        peak = far_base - 55 - int(17 * math.sin(idx * 1.37))
        if p_biome == "snow":
            pygame.draw.polygon(screen, far_col, ((bx-20,far_base+24),(bx+82,peak),(bx+190,far_base+24)))
            pygame.draw.polygon(screen, (220,233,241), ((bx+82,peak),(bx+55,peak+39),(bx+83,peak+26),(bx+111,peak+42)))
        elif p_biome == "desert":
            pygame.draw.polygon(screen, far_col, ((bx-20,far_base+24),(bx+45,peak+28),(bx+102,peak),(bx+190,far_base+24)))
            pygame.draw.line(screen, (221,174,120), (bx+45,peak+28),(bx+102,peak),2)
        else:
            pygame.draw.polygon(screen, far_col, ((bx-20,far_base+24),(bx+82,peak),(bx+190,far_base+24)))
            pygame.draw.polygon(screen, (143,171,139), ((bx+82,peak),(bx+108,peak+36),(bx+58,peak+36)))
        mid_x = idx * 170
        hill_h = 35 + int(12 * math.sin(idx * 1.8))
        pygame.draw.polygon(screen, mid_col, ((mid_x-20,mid_base+35),(mid_x+72,mid_base-hill_h),(mid_x+174,mid_base+35)))

    # A thin atmospheric horizon band and a few tiny bird silhouettes add depth
    # without introducing camera parallax or background drift.
    horizon_y = max(0, min(view_h - 1, surface_y - 8))
    haze_col = (177, 202, 207) if daylight > 0.35 else (42, 58, 82)
    pygame.draw.line(screen, haze_col, (0, horizon_y), (view_w, horizon_y), 2)
    if daylight > 0.42 and p_biome != "snow":
        for bx, by in ((view_w * 0.19, 92), (view_w * 0.23, 101), (view_w * 0.68, 84)):
            bx, by = int(bx), int(by)
            if by < surface_y - 55:
                pygame.draw.line(screen, (56, 67, 78), (bx - 4, by), (bx, by + 2), 1)
                pygame.draw.line(screen, (56, 67, 78), (bx, by + 2), (bx + 4, by), 1)

    if p_biome in ("forest","plains","snow"):
        tree_col = (38,76,58) if daylight > 0.3 else (20,43,39)
        if p_biome == "snow":
            tree_col = (54,79,104) if daylight > 0.3 else (24,39,60)
        for idx in range(-2, view_w // 118 + 4):
            txp = idx * 118
            base = int(surface_y - 2 + 8 * math.sin(idx * 1.45))
            if p_biome == "snow":
                pygame.draw.rect(screen,(83,66,51),(txp+28,base-55,6,58))
                for tier in range(4):
                    yy=base-70+tier*15; half=25-tier*5
                    pygame.draw.polygon(screen,tree_col,((txp+31,yy),(txp+31-half,yy+29),(txp+31+half,yy+29)))
            else:
                pygame.draw.rect(screen,(78,57,42),(txp+28,base-45,7,48))
                for tier in range(3):
                    yy=base-62+tier*17; half=30-tier*7
                    pygame.draw.polygon(screen,tree_col,((txp+31,yy),(txp+31-half,yy+34),(txp+31+half,yy+34)))
    elif p_biome == "desert":
        dune_col = (198,148,91) if daylight > 0.3 else (82,62,54)
        for idx in range(-2, view_w // 180 + 4):
            pygame.draw.ellipse(screen,dune_col,(idx*180,int(surface_y-15),210,52))

    min_x = max(0, int(camera_x // TILE) - 1)
    max_x = min(WORLD_W - 1, int((camera_x + view_w) // TILE) + 1)
    min_y = max(0, int(camera_y // TILE) - 1)
    max_y = min(WORLD_H - 1, int((camera_y + view_h) // TILE) + 1)

    for ty in range(min_y, max_y + 1):
        for tx in range(min_x, max_x + 1):
            w_b = world[ty][tx]
            t_b = tree_layer[ty][tx]
            wall_b = background_layer[ty][tx]
            underground = ty > surface_map[tx] + 1
            canopy_b = tree_canopy_layer[ty][tx]
            if w_b == AIR and t_b == AIR and canopy_b == AIR and wall_b == AIR:
                continue
            r = pygame.Rect(tx * TILE - round(camera_x), ty * TILE - round(camera_y), TILE, TILE)
            if wall_b != AIR:
                wall_tex = _BACKGROUND_TEXTURES.get(wall_b)
                if wall_tex is None:
                    wall_tex = block_texture(wall_b).copy()
                    wall_tex.fill((154, 158, 170), special_flags=pygame.BLEND_RGB_MULT)
                    wall_tex.set_alpha(174)
                    _BACKGROUND_TEXTURES[wall_b] = wall_tex
                screen.blit(wall_tex, r.topleft)
                if underground:
                    # Deterministic per-tile geological detail keeps the wall layer
                    # from reading as a repeated flat stone wallpaper.
                    seed = (tx * 92821 + ty * 68917 + 64064) & 0xFFFFFFFF
                    if seed % 5 == 0:
                        yy = r.y + 7 + (seed >> 4) % 17
                        pygame.draw.line(screen, (67, 68, 78), (r.x + 5, yy),
                                         (r.x + 12 + (seed % 13), yy + 2), 1)
                        pygame.draw.line(screen, (132, 132, 143), (r.x + 6, yy - 1),
                                         (r.x + 12 + (seed % 13), yy), 1)
                    elif seed % 11 == 0:
                        fleck = (104, 157, 166) if seed % 22 == 0 else (119, 112, 139)
                        pygame.draw.rect(screen, fleck, (r.x + 8, r.y + 9, 2, 2))
                        pygame.draw.rect(screen, (177, 183, 194), (r.x + 9, r.y + 8, 1, 1))
                    elif seed % 17 == 0:
                        band_y = r.y + 21
                        pygame.draw.line(screen, (75, 77, 88), (r.x + 3, band_y), (r.right - 4, band_y + 1), 1)
                        pygame.draw.line(screen, (137, 139, 151), (r.x + 5, band_y - 1), (r.right - 7, band_y), 1)
                    elif seed % 23 == 0:
                        vein_col = (73, 142, 157) if seed % 46 == 0 else (116, 105, 142)
                        pygame.draw.line(screen, vein_col, (r.x + 8, r.y + 8),
                                         (r.x + 15, r.y + 12), 2)
                        pygame.draw.rect(screen, (174, 197, 205), (r.x + 13, r.y + 11, 2, 2))
            # Terraria-style player-crafted walls on tree_layer render behind foreground blocks.
            if t_b in WALL_BLOCKS:
                draw_block(screen, t_b, r, tx=tx, ty=ty, layer="tree")
            if w_b != AIR:
                draw_block(screen, w_b, r, tx=tx, ty=ty, layer="world")
            if t_b != AIR and t_b not in WALL_BLOCKS:
                draw_block(screen, t_b, r, tx=tx, ty=ty, layer="tree")
            # Leaves are a foreground layer: when removed, the preserved log
            # underneath becomes visible without changing the trunk data.
            if canopy_b != AIR:
                draw_block(screen, canopy_b, r, tx=tx, ty=ty, layer="tree")
            if underground and not explored_tiles[ty][tx]:
                # Keep the terrain silhouette in place instead of making it
                # disappear. Discovery is persistent and removes this veil.
                screen.blit(_cached_fog_tile(), r.topleft)
            if mining_target is not None and mining_target[0] == tx and mining_target[1] == ty:
                draw_mining_cracks(screen, r, mining_progress / max(0.01, mining_duration))

    # Render each house as a coherent pixel-art structure, not a stack of repeated block tiles.
    draw_house_facades(camera_x, camera_y, view_w, view_h)

    # Nearby houses advertise their door interaction without adding a new
    # HUD system; the prompt follows the world camera and disappears at range.
    for facade in generated_facades:
        fx, fy = int(facade.get("door_x", -1)), int(facade.get("door_y", -1))
        if in_bounds(fx, fy) and tree_layer[fy][fx] in (DOOR_CLOSED, DOOR_OPEN):
            if math.hypot(player.centerx / TILE - fx, player.centery / TILE - fy) <= 3.2:
                prompt = SMALL.render("E  ENTER", True, (247, 226, 174))
                sx = fx * TILE - round(camera_x) + TILE // 2 - prompt.get_width() // 2
                sy = fy * TILE - round(camera_y) - TILE - 18
                screen.blit(prompt, (sx, sy))
                break

    tx_t, ty_t = target_tile()
    if in_bounds(tx_t, ty_t) and within_reach(tx_t, ty_t) and not inventory_open and not furnace_open and not pause_menu_open:
        if block_at(tx_t, ty_t) != AIR or tree_layer[ty_t][tx_t] != AIR or tree_canopy_layer[ty_t][tx_t] != AIR or background_layer[ty_t][tx_t] != AIR or (isinstance(HOTBAR[selected_slot], int) and HOTBAR[selected_slot] in PLACEABLE):
            pygame.draw.rect(
                screen, (255, 255, 220),
                (tx_t * TILE - round(camera_x), ty_t * TILE - round(camera_y), TILE, TILE), 2,
            )

    for animal in animals:
        if animal["alive"]:
            ax, ay = round(animal["x"] - camera_x), round(animal["y"] - camera_y)
            if -80 <= ax <= view_w + 80 and -80 <= ay <= view_h + 80:
                draw_animal_sprite(screen, animal, ax, ay)

    for fish in fish_entities:
        fx, fy = round(fish["x"] - camera_x), round(fish["y"] - camera_y)
        if -40 <= fx <= view_w + 40 and -30 <= fy <= view_h + 30:
            draw_fish_entity(screen, fish, fx, fy)

    for mob in hostiles:
        if mob["alive"]:
            hx, hy = round(mob["x"] - camera_x), round(mob["y"] - camera_y)
            if -80 <= hx <= view_w + 80 and -80 <= hy <= view_h + 80:
                draw_hostile_sprite(screen, mob, hx, hy)

    draw_dropped_items()
    draw_arrows_world()
    draw_player(screen)

    # Fireflies appear only in visible forest tiles at night. Their positions
    # are deterministic functions of tile and world time (no particle churn).
    if daylight < 0.30 and weather_state != "storm" and player.centery <= (surface_map[p_tx] + 2) * TILE:
        for fx in range(min_x, max_x + 1):
            if fx >= len(biome_map) or biome_map[fx] != "forest" or ((fx * 37 + 11) % 5) != 0:
                continue
            phase = world_time * math.tau * 3.0 + fx * 1.73
            fy = surface_map[fx] * TILE - camera_y - 15 - int((math.sin(phase) + 1.0) * 8)
            fpx = fx * TILE - camera_x + 8 + int((math.sin(phase * 0.7) + 1.0) * 7)
            if -4 <= fpx <= view_w + 4 and 0 <= fy <= view_h:
                pygame.draw.circle(screen, (168, 218, 132), (int(fpx), int(fy)), 2)
                if int(phase * 3) % 3 == 0:
                    pygame.draw.circle(screen, (211, 235, 158), (int(fpx), int(fy)), 1)

    for p in particles:
        pygame.draw.rect(screen, p["color"], (round(p["x"] - camera_x), round(p["y"] - camera_y), p["size"], p["size"]))

    light_sources = get_active_light_sources()

    night_factor = max(0.0, min(1.0, (0.42 - daylight) / 0.42))
    p_depth = max(0, (player.centery // TILE) - surface_map[max(0, min(WORLD_W - 1, player.centerx // TILE))])
    cave_factor = max(0.0, min(1.0, (p_depth - 1) / 9.0))
    storm_factor = 0.24 if weather_state == "storm" else (0.12 if weather_state == "rain" else 0.0)
    darkness_alpha = int(min(166, max(night_factor * 126, cave_factor * 96) + storm_factor * 42))

    if darkness_alpha > 8 or light_sources:
        dark_surf = _cached_render_surface("darkness_overlay", (view_w, view_h), pygame.SRCALPHA)
        dark_surf.fill((0, 0, 0, 0))
        if darkness_alpha > 8:
            dark_surf.fill((10, 13, 24, darkness_alpha))
        for lx_w, ly_w, l_rad, l_col in light_sources:
            sx = int(lx_w - camera_x)
            sy = int(ly_w - camera_y)
            if -l_rad * 2 <= sx <= view_w + l_rad * 2 and -l_rad * 2 <= sy <= view_h + l_rad * 2:
                if darkness_alpha > 8:
                    # Reuse a precomputed soft radial mask for each radius and
                    # darkness level. This avoids repeated per-frame allocations.
                    mask = _get_light_mask(l_rad, darkness_alpha)
                    dark_surf.blit(mask, (sx - l_rad, sy - l_rad),
                                   special_flags=pygame.BLEND_RGBA_SUB)
        if darkness_alpha > 8:
            screen.blit(dark_surf, (0, 0))

        for lx_w, ly_w, l_rad, l_col in light_sources:
            sx = int(lx_w - camera_x)
            sy = int(ly_w - camera_y)
            if -l_rad * 2 <= sx <= view_w + l_rad * 2 and -l_rad * 2 <= sy <= view_h + l_rad * 2:
                glow = _get_glow_sprite(l_rad, l_col)
                screen.blit(glow, (sx - l_rad, sy - l_rad))

    # V84 atmosphere grade: a restrained cool dusk/cave tint and warm desert
    # haze tie the world together without changing tile art or allocating surfaces.
    grade_alpha = int(8 + (1.0 - daylight) * 13 + (6 if p_biome == "snow" else 0))
    if p_depth > 5:
        grade_color = (16, 23, 42, min(34, grade_alpha + 12))
    elif p_biome == "desert":
        grade_color = (86, 54, 24, grade_alpha)
    elif p_biome == "snow":
        grade_color = (42, 75, 112, grade_alpha)
    elif p_biome == "forest":
        grade_color = (25, 61, 43, grade_alpha)
    else:
        grade_color = (31, 48, 67, grade_alpha)
    grade = _cached_render_surface("v84_atmosphere_grade", (view_w, view_h), pygame.SRCALPHA)
    grade.fill(grade_color)
    screen.blit(grade, (0, 0))
    draw_weather()


# ---------------------------------------------------------------------------
# UI Panels, Inventory, Furnace, Chest, Pause Menu & Start Screen
# ---------------------------------------------------------------------------

def _draw_mc_panel(surface, rect, fill=(198, 198, 198)):
    """Draw a crisp, layered inventory panel with a warm timber/stone frame."""
    if rect.width <= 0 or rect.height <= 0:
        return
    pygame.draw.rect(surface, (13, 19, 27), rect.inflate(6, 6))
    pygame.draw.rect(surface, (38, 49, 56), rect.inflate(2, 2))
    pygame.draw.rect(surface, (184, 145, 83), rect)
    inner = rect.inflate(-4, -4)
    if inner.width <= 0 or inner.height <= 0:
        return
    pygame.draw.rect(surface, fill, inner)
    pygame.draw.rect(surface, (226, 203, 154), inner, 1)
    grain_a = (min(255, fill[0] + 7), min(255, fill[1] + 7), min(255, fill[2] + 7))
    grain_b = (max(0, fill[0] - 7), max(0, fill[1] - 7), max(0, fill[2] - 7))
    for yy in range(inner.y + 9, inner.bottom - 4, 18):
        pygame.draw.line(surface, grain_a, (inner.x + 5, yy), (inner.right - 6, yy), 1)
        if yy + 8 < inner.bottom - 3:
            pygame.draw.line(surface, grain_b, (inner.x + 5, yy + 8), (inner.right - 6, yy + 8), 1)
    pygame.draw.line(surface, (247, 224, 177), (inner.x + 1, inner.y + 1), (inner.right - 2, inner.y + 1), 2)
    pygame.draw.line(surface, (247, 224, 177), (inner.x + 1, inner.y + 1), (inner.x + 1, inner.bottom - 2), 2)
    pygame.draw.line(surface, (103, 72, 48), (inner.x + 2, inner.bottom - 2), (inner.right - 2, inner.bottom - 2), 2)
    pygame.draw.line(surface, (103, 72, 48), (inner.right - 2, inner.y + 2), (inner.right - 2, inner.bottom - 2), 2)
    pygame.draw.rect(surface, (52, 40, 31), inner, 1)


def _draw_mc_slot(surface, rect, highlighted=False, is_output=False):
    """Minecraft-inspired recessed slot with a strong bevel and clear focus."""
    pygame.draw.rect(surface, (28, 25, 24), rect)
    outer = rect.inflate(-2, -2)
    pygame.draw.rect(surface, (82, 76, 68), outer)
    inner = rect.inflate(-6, -6)
    pygame.draw.rect(surface, (49, 47, 44), inner)
    pygame.draw.line(surface, (173, 164, 145), (outer.x + 1, outer.y + 1), (outer.right - 2, outer.y + 1), 2)
    pygame.draw.line(surface, (173, 164, 145), (outer.x + 1, outer.y + 1), (outer.x + 1, outer.bottom - 2), 2)
    pygame.draw.line(surface, (35, 32, 30), (outer.x + 1, outer.bottom - 2), (outer.right - 2, outer.bottom - 2), 2)
    pygame.draw.line(surface, (35, 32, 30), (outer.right - 2, outer.y + 1), (outer.right - 2, outer.bottom - 2), 2)
    pygame.draw.rect(surface, (104, 99, 89), inner, 1)
    if highlighted:
        pygame.draw.rect(surface, (255, 231, 125), rect, 2)
        pygame.draw.rect(surface, (255, 248, 205), rect.inflate(-4, -4), 1)
    elif is_output:
        pygame.draw.rect(surface, (223, 190, 91), rect, 2)


def _draw_slot_stack(surface, rect, stack, is_hotbar_index=None, show_durability=True):
    if stack is None or stack[1] <= 0:
        return
    item, cnt = stack[0], stack[1]
    icon_rect = pygame.Rect(rect.x + 6, rect.y + 6, rect.width - 12, rect.height - 12)
    draw_item_icon(surface, item, icon_rect)
    if show_durability and is_tool_item(item):
        ratio = get_tool_durability_ratio(item)
        if ratio < 0.999:
            bar_w = rect.width - 10
            bar_x = rect.x + 5
            bar_y = rect.bottom - 6
            pygame.draw.rect(surface, (24, 24, 24), (bar_x, bar_y, bar_w, 3))
            col = (80, 220, 90) if ratio > 0.5 else ((235, 195, 50) if ratio > 0.22 else (225, 60, 60))
            pygame.draw.rect(surface, col, (bar_x, bar_y, max(1, int(bar_w * ratio)), 3))
    if creative_mode and is_hotbar_index is not None:
        cnt_lbl = SMALL.render("∞", True, (255, 255, 255))
        cnt_shd = SMALL.render("∞", True, (30, 30, 30))
        cx, cy = rect.right - cnt_lbl.get_width() - 4, rect.bottom - cnt_lbl.get_height() - 2
        surface.blit(cnt_shd, (cx + 1, cy + 1))
        surface.blit(cnt_lbl, (cx, cy))
    elif cnt > 1:
        cnt_lbl = SMALL.render(str(cnt), True, (255, 255, 255))
        cnt_shd = SMALL.render(str(cnt), True, (30, 30, 30))
        cx, cy = rect.right - cnt_lbl.get_width() - 4, rect.bottom - cnt_lbl.get_height() - 2
        surface.blit(cnt_shd, (cx + 1, cy + 1))
        surface.blit(cnt_lbl, (cx, cy))
    if is_hotbar_index is not None:
        key_lbl = SMALL.render(str(is_hotbar_index + 1), True, (235, 235, 235))
        surface.blit(key_lbl, (rect.x + 3, rect.y + 1))


def get_ui_layout():
    # Chests and furnaces retain their focused container layout. The normal
    # inventory uses one combined character + crafting + storage screen.
    integrated = inventory_open and open_chest_pos is None and not furnace_open
    if integrated:
        panel = pygame.Rect(20, 28, SCREEN_W - 40, SCREEN_H - 56)
        slot_sz, gap = 32, 4
        inv_x, inv_y = 42, 356
        hotbar_y = 478
        layout = {
            "panel": panel, "slot_sz": slot_sz, "gap": gap,
            "grid_x": inv_x, "inv_top_y": inv_y, "hotbar_y": hotbar_y,
            "tab_main": pygame.Rect(-100, -100, 0, 0),
            "tab_eq": pygame.Rect(-100, -100, 0, 0),
            "inv_slots": [], "hotbar_slots": [], "chest_slots": [],
            "craft_slots": [], "craft_output": None, "equipped_slots": [],
            "armor_rects": {}, "offhand_rect": pygame.Rect(0, 0, 0, 0),
            "player_preview": pygame.Rect(690, 104, 86, 190),
            "recipe_rect": pygame.Rect(390, 316, 250, 145),
            "furnace_input": None, "furnace_fuel": None, "furnace_output": None,
            "furnace_arrow": None, "furnace_flame": None,
        }
        for r in range(3):
            for c in range(9):
                layout["inv_slots"].append(pygame.Rect(inv_x + c * (slot_sz + gap), inv_y + r * (slot_sz + gap), slot_sz, slot_sz))
        for c in range(HOTBAR_SLOTS):
            layout["hotbar_slots"].append(pygame.Rect(inv_x + c * (slot_sz + gap), hotbar_y, slot_sz, slot_sz))
        layout["creative_rect"] = pygame.Rect(32, 70, 356, 240)

        # A placed crafting table unlocks the standard 3x3 crafting grid;
        # hand-crafting remains 2x2.
        craft_sz = 27
        craft_gap = 4
        craft_x, craft_y = 402, 112
        for r in range(craft_grid_size):
            for c in range(craft_grid_size):
                layout["craft_slots"].append(pygame.Rect(craft_x + c * (craft_sz + craft_gap), craft_y + r * (craft_sz + craft_gap), craft_sz, craft_sz))
        grid_w = craft_grid_size * craft_sz + (craft_grid_size - 1) * craft_gap
        layout["craft_output"] = pygame.Rect(craft_x + grid_w + 35, craft_y + max(0, (grid_w - 34) // 2), 34, 34)

        # Armor slots are grouped beside the preview; six accessory/equipment
        # slots and the offhand are always available on this same screen.
        armor_x, armor_y = 812, 104
        for i, key in enumerate(ARMOR_SLOTS):
            layout["armor_rects"][key] = pygame.Rect(armor_x, armor_y + i * 42, 34, 34)
        # Shield/offhand is now visually grouped with armor, beneath boots.
        layout["offhand_rect"] = pygame.Rect(armor_x, armor_y + len(ARMOR_SLOTS) * 42, 34, 34)
        eq_x, eq_y = 654, 350
        for i in range(EQUIPPED_SLOT_COUNT):
            layout["equipped_slots"].append(pygame.Rect(eq_x + i * 34, eq_y, 30, 30))
        return layout

    is_tombstone_ui = bool(open_chest_pos and block_at(open_chest_pos[0], open_chest_pos[1]) == TOMBSTONE)
    panel_w, panel_h = (700, 570) if is_tombstone_ui else (560, 396)
    panel_x = (SCREEN_W - panel_w) // 2
    panel_y = (SCREEN_H - panel_h) // 2
    panel_rect = pygame.Rect(panel_x, panel_y, panel_w, panel_h)
    slot_sz = 36
    gap = 4
    grid_w = 9 * slot_sz + 8 * gap
    grid_x = panel_x + (panel_w - grid_w) // 2
    hotbar_y = panel_y + panel_h - 48
    inv_top_y = hotbar_y - (3 * slot_sz + 2 * gap) - 10
    tab_main_rect = pygame.Rect(panel_x + 14, panel_y + 8, 92, 22)
    tab_eq_rect = pygame.Rect(panel_x + 112, panel_y + 8, 108, 22)
    layout = {
        "panel": panel_rect, "slot_sz": slot_sz, "gap": gap,
        "grid_x": grid_x, "inv_top_y": inv_top_y, "hotbar_y": hotbar_y,
        "tab_main": tab_main_rect, "tab_eq": tab_eq_rect,
        "inv_slots": [], "hotbar_slots": [], "chest_slots": [],
        "craft_slots": [], "craft_output": None, "equipped_slots": [],
        "armor_rects": {}, "offhand_rect": None,
        "furnace_input": None, "furnace_fuel": None, "furnace_output": None,
        "furnace_arrow": None, "furnace_flame": None,
    }
    for r in range(3):
        for c in range(9):
            layout["inv_slots"].append(pygame.Rect(grid_x + c * (slot_sz + gap), inv_top_y + r * (slot_sz + gap), slot_sz, slot_sz))
    hb_w = HOTBAR_SLOTS * slot_sz + (HOTBAR_SLOTS - 1) * gap
    hb_x = panel_x + (panel_w - hb_w) // 2
    for c in range(HOTBAR_SLOTS):
        layout["hotbar_slots"].append(pygame.Rect(hb_x + c * (slot_sz + gap), hotbar_y, slot_sz, slot_sz))
    if inv_active_tab == "equipped":
        eq_start_x = grid_x + (grid_w - (EQUIPPED_SLOT_COUNT * (slot_sz + gap) - gap)) // 2
        eq_y = panel_y + 92
        for i in range(EQUIPPED_SLOT_COUNT):
            layout["equipped_slots"].append(pygame.Rect(eq_start_x + i * (slot_sz + gap), eq_y, slot_sz, slot_sz))
    elif open_chest_pos is not None:
        c_start_x = grid_x + (grid_w - (9 * (slot_sz + gap) - gap)) // 2
        c_top_y = panel_y + 38
        chest_rows = 6 if open_chest_pos and block_at(open_chest_pos[0], open_chest_pos[1]) == TOMBSTONE else 2
        for r in range(chest_rows):
            for c in range(9):
                layout["chest_slots"].append(pygame.Rect(c_start_x + c * (slot_sz + gap), c_top_y + r * (slot_sz + gap), slot_sz, slot_sz))
    elif furnace_open:
        f_base_x = panel_x + 175
        f_base_y = panel_y + 52
        layout["furnace_input"] = pygame.Rect(f_base_x, f_base_y, slot_sz, slot_sz)
        layout["furnace_flame"] = pygame.Rect(f_base_x + 8, f_base_y + slot_sz + 8, 20, 20)
        layout["furnace_fuel"] = pygame.Rect(f_base_x, f_base_y + slot_sz + 32, slot_sz, slot_sz)
        layout["furnace_arrow"] = pygame.Rect(f_base_x + slot_sz + 24, f_base_y + 28, 36, 20)
        layout["furnace_output"] = pygame.Rect(f_base_x + slot_sz + 76, f_base_y + 22, slot_sz + 4, slot_sz + 4)
    elif craft_grid:
        g_sz = craft_grid_size
        c_grid_w = g_sz * slot_sz + (g_sz - 1) * gap
        c_start_x = panel_x + 150
        c_start_y = panel_y + (38 if g_sz >= 3 else 52)
        for r in range(g_sz):
            for c in range(g_sz):
                layout["craft_slots"].append(pygame.Rect(c_start_x + c * (slot_sz + gap), c_start_y + r * (slot_sz + gap), slot_sz, slot_sz))
        out_x = c_start_x + c_grid_w + 56
        out_y = c_start_y + (c_grid_w - (slot_sz + 4)) // 2
        layout["craft_output"] = pygame.Rect(out_x, out_y, slot_sz + 4, slot_sz + 4)
    return layout


def get_ui_hitboxes():
    layout = get_ui_layout()
    boxes = []
    for idx, rect in enumerate(layout["hotbar_slots"]):
        boxes.append((rect, "hotbar", idx))
    for idx, rect in enumerate(layout["inv_slots"]):
        boxes.append((rect, "inv", idx))
    if layout.get("armor_rects"):
        for key, rect in layout["armor_rects"].items():
            boxes.append((rect, f"armor:{key}", 0))
        for idx, rect in enumerate(layout["equipped_slots"]):
            boxes.append((rect, "equipped", idx))
        boxes.append((layout["offhand_rect"], "offhand", 0))
        for idx, rect in enumerate(layout["craft_slots"]):
            boxes.append((rect, "craft", idx))
        if layout["craft_output"] is not None:
            boxes.append((layout["craft_output"], "craft_output", 0))
        return boxes
    if inv_active_tab == "equipped":
        for idx, rect in enumerate(layout["equipped_slots"]):
            boxes.append((rect, "equipped", idx))
        return boxes
    chest_offset = (tombstone_page * 54) if open_chest_pos and block_at(open_chest_pos[0], open_chest_pos[1]) == TOMBSTONE else 0
    for idx, rect in enumerate(layout["chest_slots"]):
        boxes.append((rect, "chest", idx + chest_offset))
    for idx, rect in enumerate(layout["craft_slots"]):
        boxes.append((rect, "craft", idx))
    if layout["craft_output"] is not None:
        boxes.append((layout["craft_output"], "craft_output", 0))
    if layout["furnace_input"] is not None:
        boxes.append((layout["furnace_input"], "furnace:input", 0))
    if layout["furnace_fuel"] is not None:
        boxes.append((layout["furnace_fuel"], "furnace:fuel", 0))
    if layout["furnace_output"] is not None:
        boxes.append((layout["furnace_output"], "furnace:output", 0))
    return boxes


def _recipe_requirements(recipe):
    _rw, _rh, pattern, _output, _amount = recipe
    requirements = {}
    for row in pattern:
        for item in row:
            if item is not None:
                requirements[item] = requirements.get(item, 0) + 1
    return requirements


def _recipe_is_available(recipe):
    rw, rh, _pattern, _output, _amount = recipe
    if rw > craft_grid_size or rh > craft_grid_size:
        return False
    return all(item_count(item) >= count for item, count in _recipe_requirements(recipe).items())


def _auto_fill_recipe_from_book(recipe_index):
    global craft_grid, craft_output
    if not 0 <= recipe_index < len(RECIPES):
        return False
    recipe = RECIPES[recipe_index]
    rw, rh, pattern, output, amount = recipe
    if rw > craft_grid_size or rh > craft_grid_size:
        say("Place a Crafting Table to use this 3x3 recipe.")
        return False

    # Put any existing grid ingredients back into the normal inventory before
    # checking and arranging the selected recipe.
    sync_dicts_from_ui_slots()
    craft_grid = [None for _ in range(craft_grid_size * craft_grid_size)]
    craft_output = None
    rebuild_ui_slots_from_dicts()

    available = {}
    for stack in hotbar_stacks + inv_slots:
        if stack is not None and stack[1] > 0:
            available[stack[0]] = available.get(stack[0], 0) + stack[1]
    required = _recipe_requirements(recipe)
    if any(available.get(item, 0) < count for item, count in required.items()):
        say("You don't have all the ingredients for that recipe.")
        return False

    source_slots = hotbar_stacks + inv_slots
    for row_i in range(rh):
        for col_i in range(rw):
            item = pattern[row_i][col_i] if col_i < len(pattern[row_i]) else None
            if item is None:
                continue
            placed = False
            for stack in source_slots:
                if stack is not None and stack[0] == item and stack[1] > 0:
                    stack[1] -= 1
                    if stack[1] <= 0:
                        stack[1] = 0
                    craft_grid[row_i * craft_grid_size + col_i] = [item, 1]
                    placed = True
                    break
            if not placed:
                # The availability check above makes this a defensive fallback.
                say("Couldn't arrange that recipe; try reopening the inventory.")
                rebuild_ui_slots_from_dicts()
                return False

    for slots in (hotbar_stacks, inv_slots):
        for idx, stack in enumerate(slots):
            if stack is not None and stack[1] <= 0:
                slots[idx] = None
    sync_dicts_from_ui_slots()
    update_craft_output()
    say(f"Recipe arranged: {item_label(output)} ×{amount}.")
    return True


def _recipe_book_metrics(rect):
    per_page = 6
    ordered_recipes = sorted(
        enumerate(RECIPES),
        key=lambda pair: (not _recipe_is_available(pair[1]), pair[0])
    )
    pages = max(1, (len(ordered_recipes) + per_page - 1) // per_page)
    page = recipe_book_page % pages
    tiles = []
    visible = ordered_recipes[page * per_page:(page + 1) * per_page]
    for local_i, (recipe_index, recipe) in enumerate(visible):
        col, row = local_i % 3, local_i // 3
        tile = pygame.Rect(rect.x + 6 + col * 79, rect.y + 29 + row * 43, 72, 39)
        tiles.append((recipe_index, recipe, tile))
    left = pygame.Rect(rect.x + 7, rect.bottom - 15, 22, 12)
    right = pygame.Rect(rect.right - 29, rect.bottom - 15, 22, 12)
    return pages, page, tiles, left, right


def _draw_recipe_book_grid(rect):
    _draw_mc_panel(screen, rect, fill=(202, 194, 170))
    pages, page, tiles, left, right = _recipe_book_metrics(rect)
    screen.blit(SMALL.render("RECIPE BOOK", True, (49, 48, 41)), (rect.x + 8, rect.y + 7))
    pygame.draw.line(screen, (119, 99, 71), (rect.x + 8, rect.y + 23), (rect.right - 8, rect.y + 23), 1)
    mx, my = pygame.mouse.get_pos()
    for _idx, recipe, tile in tiles:
        available = _recipe_is_available(recipe)
        hovered = tile.collidepoint(mx, my)
        fill = (153, 183, 139) if available else (151, 148, 136)
        if hovered:
            fill = (177, 202, 157) if available else (170, 166, 151)
        pygame.draw.rect(screen, (53, 63, 52), tile.inflate(2, 2))
        pygame.draw.rect(screen, fill, tile)
        pygame.draw.rect(screen, (92, 112, 82) if available else (104, 99, 88), tile, 1)
        rw, rh, _pattern, output, amount = recipe
        icon_rect = pygame.Rect(tile.centerx - 11, tile.y + 2, 22, 22)
        draw_item_icon(screen, output, icon_rect)
        label = item_label(output)
        if len(label) > 11:
            label = label[:10] + "…"
        name_surf = SMALL.render(label, True, (37, 47, 37))
        screen.blit(name_surf, (tile.centerx - name_surf.get_width() // 2, tile.y + 25))
        if amount > 1:
            qty = SMALL.render(str(amount), True, (255, 255, 255))
            screen.blit(qty, (tile.right - qty.get_width() - 3, tile.y + 2))
        if rw > craft_grid_size or rh > craft_grid_size:
            pygame.draw.line(screen, (112, 66, 58), (tile.right - 8, tile.y + 4), (tile.right - 4, tile.y + 8), 2)

    pygame.draw.rect(screen, (130, 121, 101), left)
    pygame.draw.rect(screen, (130, 121, 101), right)
    pygame.draw.polygon(screen, (47, 48, 40), [(left.x + 15, left.y + 2), (left.x + 7, left.y + 6), (left.x + 15, left.y + 10)])
    pygame.draw.polygon(screen, (47, 48, 40), [(right.x + 7, right.y + 2), (right.x + 15, right.y + 6), (right.x + 7, right.y + 10)])
    page_text = SMALL.render(f"{page + 1}/{pages}", True, (64, 59, 48))
    screen.blit(page_text, (rect.centerx - page_text.get_width() // 2, rect.bottom - 15))


def _handle_recipe_book_click(rect, pos):
    global recipe_book_page
    pages, page, tiles, left, right = _recipe_book_metrics(rect)
    if left.collidepoint(pos):
        recipe_book_page = max(0, page - 1)
        return True
    if right.collidepoint(pos):
        recipe_book_page = (page + 1) % pages
        return True
    for recipe_index, _recipe, tile in tiles:
        if tile.collidepoint(pos):
            _auto_fill_recipe_from_book(recipe_index)
            return True
    return rect.collidepoint(pos)


def _draw_recipe_book_sidebar(panel):
    if creative_mode or not settings.get("show_recipes", True):
        return
    book_w = 212
    book_x = panel.right + 10
    if book_x + book_w > SCREEN_W - 8:
        book_x = panel.x - book_w - 10
    if book_x < 8:
        return
    _draw_recipe_book_grid(pygame.Rect(book_x, panel.y, book_w, panel.height))


CREATIVE_CATEGORIES = [
    "All", "Building", "Natural", "Ores", "Wood", "Decor",
    "Tools", "Weapons", "Armour", "Food", "Utility", "Resources",
]
CREATIVE_TAB_LABELS = {
    "All": "All", "Building": "Build", "Natural": "Nature", "Ores": "Ores",
    "Wood": "Wood", "Decor": "Decor", "Tools": "Tools", "Weapons": "Combat",
    "Armour": "Armour", "Food": "Food", "Utility": "Utility", "Resources": "Misc",
}

_CREATIVE_BUILDING_BLOCKS = {STONE, COBBLESTONE, STONE_BRICK, GLASS, PLANKS, BIRCH_PLANKS, SPRUCE_PLANKS, WOOD_WALL, STONE_WALL, FENCE, DOOR_CLOSED, LADDER, BED}
_CREATIVE_NATURAL_BLOCKS = {GRASS, DIRT, FARMLAND, SAND, SANDSTONE, SNOW_BLOCK, SNOW_LAYER, CACTUS, FLOWER, TALL_GRASS, FERN, BUSH, MUSHROOM, BLUE_FLOWER, SHELF_MUSHROOM, BEE_NEST, FALLEN_LOG, WATER, KELP, CORAL, OCEAN_FISH, CAVE_MOSS, GLOW_CRYSTAL, STALACTITE, STALAGMITE, CAVE_FLOOR, SAPLING, BIRCH_SAPLING, SPRUCE_SAPLING, LEAVES, BIRCH_LEAVES, SPRUCE_LEAVES, WHEAT_CROP, CARROT_CROP, SUGAR_CANE, RAIL}
_CREATIVE_ORE_ITEMS = {COAL, IRON_ORE, GOLD_ORE, DIAMOND_ORE, "coal", "raw_iron", "raw_gold", "iron_ingot", "gold_ingot", "diamond"}
_CREATIVE_WOOD_ITEMS = {WOOD, BIRCH_WOOD, SPRUCE_WOOD, LEAVES, BIRCH_LEAVES, SPRUCE_LEAVES, SAPLING, BIRCH_SAPLING, SPRUCE_SAPLING, PLANKS, BIRCH_PLANKS, SPRUCE_PLANKS, "stick"}
_CREATIVE_DECOR_BLOCKS = {TORCH, LANTERN, FENCE, DOOR_CLOSED, BED, WOOD_WALL, STONE_WALL, LADDER, TOMBSTONE, FLOWER, GLASS, FERN, BUSH, MUSHROOM, BLUE_FLOWER, SHELF_MUSHROOM, BEE_NEST, FALLEN_LOG, KELP, CORAL, OCEAN_FISH, CAVE_MOSS, GLOW_CRYSTAL, STALACTITE, STALAGMITE}
_CREATIVE_UTILITY_BLOCKS = {CRAFTING_TABLE, FURNACE, CHEST, BED, DOOR_CLOSED, LADDER, TORCH, LANTERN, TOMBSTONE}


def get_all_creative_items() -> list:
    """Dynamically collect every registered obtainable block and item with zero duplicates."""
    seen = set()
    items = []
    # Blocks (skip AIR and transient DOOR_OPEN which is the open state of DOOR_CLOSED)
    for b_id in BLOCKS:
        if b_id in (AIR, DOOR_OPEN):
            continue
        key = ("b", b_id)
        if key not in seen:
            seen.add(key)
            items.append(b_id)
    for r_id in RESOURCE_ITEMS:
        key = ("r", r_id)
        if key not in seen:
            seen.add(key)
            items.append(r_id)
    return items


def _item_creative_categories(item) -> set[str]:
    cats = {"All"}
    if isinstance(item, int):
        if item in _CREATIVE_BUILDING_BLOCKS:
            cats.add("Building")
        if item in _CREATIVE_NATURAL_BLOCKS:
            cats.add("Natural")
        if item in _CREATIVE_ORE_ITEMS:
            cats.add("Ores")
        if item in _CREATIVE_WOOD_ITEMS:
            cats.add("Wood")
        if item in _CREATIVE_DECOR_BLOCKS:
            cats.add("Decor")
        if item in _CREATIVE_UTILITY_BLOCKS:
            cats.add("Utility")
        if item in (WHEAT_CROP, CARROT_CROP):
            cats.add("Natural")
    elif isinstance(item, str):
        if item in _CREATIVE_ORE_ITEMS:
            cats.add("Ores")
        if item in _CREATIVE_WOOD_ITEMS:
            cats.add("Wood")
        if item.endswith(("_pickaxe", "_axe", "_shovel", "_hoe")):
            cats.add("Tools")
        if item.endswith("_sword") or item in ("bow", "arrow", "snowball"):
            cats.add("Weapons")
        if armor_slot_for_item(item) is not None:
            cats.add("Armour")
        if item in FOOD_ITEMS:
            cats.add("Food")
        if item == "shield":
            cats.add("Armour")
        if item in ("empty_bucket", "water_bucket"):
            cats.add("Utility")
            cats.add("Resources")
        if item.startswith("wool"):
            cats.add("Decor")
            cats.add("Resources")
        if item in ("leather", "bone", "slimeball", "wheat_seeds", "stick", "coal", "raw_iron", "raw_gold", "iron_ingot", "gold_ingot", "diamond", "snowball"):
            cats.add("Resources")
    if len(cats) == 1:
        cats.add("Resources")
    return cats


def get_filtered_creative_items(category: str = "All", search: str = "") -> list:
    q = search.strip().lower()
    result = []
    for item in get_all_creative_items():
        if category != "All" and category not in _item_creative_categories(item):
            continue
        if q and q not in item_label(item).lower() and q not in str(item).lower():
            continue
        result.append(item)
    return result


def _creative_catalogue_metrics(rect: pygame.Rect):
    items = get_filtered_creative_items(creative_cat_selected, creative_cat_search)
    cols, rows = 8, 3
    per_page = cols * rows
    pages = max(1, (len(items) + per_page - 1) // per_page)
    page = creative_cat_ui_page % pages

    search_rect = pygame.Rect(rect.x + 90, rect.y + 6, rect.width - 118, 20)
    clear_rect = pygame.Rect(rect.right - 24, rect.y + 6, 18, 20)

    tab_rects = []
    tab_w = (rect.width - 16 - 5 * 3) // 6
    for i, cat in enumerate(CREATIVE_CATEGORIES):
        tc, tr = i % 6, i // 6
        tab_rects.append((cat, pygame.Rect(rect.x + 8 + tc * (tab_w + 3), rect.y + 30 + tr * 20, tab_w, 18)))

    slot_sz, gap = 36, 4
    grid_w = cols * slot_sz + (cols - 1) * gap
    gx = rect.x + (rect.width - grid_w) // 2
    gy = rect.y + 76
    tiles = []
    visible = items[page * per_page:(page + 1) * per_page]
    for i, item in enumerate(visible):
        c, r = i % cols, i // cols
        tiles.append((item, pygame.Rect(gx + c * (slot_sz + gap), gy + r * (slot_sz + gap), slot_sz, slot_sz)))

    prev_rect = pygame.Rect(rect.x + 10, rect.bottom - 24, 52, 18)
    next_rect = pygame.Rect(rect.right - 62, rect.bottom - 24, 52, 18)
    return items, pages, page, search_rect, clear_rect, tab_rects, tiles, prev_rect, next_rect


def _grant_creative_item(item, amount: int):
    amt = 1 if is_tool_item(item) else max(1, min(max_stack_for(item), amount))
    if isinstance(item, int):
        inventory[item] = max(inventory.get(item, 0), amt)
    else:
        resources[item] = max(resources.get(item, 0), amt)
        if is_tool_item(item):
            ensure_tool_durability(item, force_full=True)
    # Place into selected hotbar slot if empty or already same item, else first empty hotbar/backpack slot.
    sel_stack = hotbar_stacks[selected_slot] if 0 <= selected_slot < HOTBAR_SLOTS else None
    if sel_stack is None or sel_stack[0] == item:
        hotbar_stacks[selected_slot] = [item, amt]
        HOTBAR[selected_slot] = item
    else:
        placed = False
        for i in range(HOTBAR_SLOTS):
            if hotbar_stacks[i] is None:
                hotbar_stacks[i] = [item, amt]
                HOTBAR[i] = item
                placed = True
                break
        if not placed:
            add_item_to_ui_slots(item, amt)
    sync_dicts_from_ui_slots()
    play_sound("place")
    say(f"Added {item_label(item)} x{amt} from Creative Catalogue.", 1.6)


def _draw_creative_catalogue(rect: pygame.Rect):
    _draw_mc_panel(screen, rect, fill=(188, 192, 198))
    items, pages, page, search_rect, clear_rect, tab_rects, tiles, prev_rect, next_rect = _creative_catalogue_metrics(rect)
    mx, my = pygame.mouse.get_pos()

    screen.blit(SMALL.render("CATALOGUE", True, (34, 42, 54)), (rect.x + 8, rect.y + 9))

    # Search input box
    pygame.draw.rect(screen, (248, 249, 252) if creative_cat_search_active else (228, 231, 236), search_rect)
    pygame.draw.rect(screen, (66, 126, 206) if creative_cat_search_active else (74, 80, 90), search_rect, 2 if creative_cat_search_active else 1)
    q_disp = creative_cat_search if creative_cat_search else "Search items..."
    q_col = (22, 26, 32) if creative_cat_search else (112, 118, 128)
    q_surf = SMALL.render((q_disp + ("|" if creative_cat_search_active and (pygame.time.get_ticks() // 450) % 2 == 0 else ""))[:22], True, q_col)
    screen.blit(q_surf, (search_rect.x + 5, search_rect.y + 3))

    pygame.draw.rect(screen, (186, 110, 110) if clear_rect.collidepoint(mx, my) else (152, 110, 110), clear_rect)
    pygame.draw.rect(screen, (48, 42, 42), clear_rect, 1)
    x_s = SMALL.render("x", True, (255, 255, 255))
    screen.blit(x_s, (clear_rect.centerx - x_s.get_width() // 2, clear_rect.centery - x_s.get_height() // 2))

    # Category tabs
    for cat, trect in tab_rects:
        active = (cat == creative_cat_selected)
        hovered = trect.collidepoint(mx, my)
        fill = (94, 146, 118) if active else ((162, 168, 176) if hovered else (132, 138, 148))
        pygame.draw.rect(screen, fill, trect)
        pygame.draw.rect(screen, (245, 234, 168) if active else (54, 58, 66), trect, 1)
        lbl = SMALL.render(CREATIVE_TAB_LABELS.get(cat, cat), True, (255, 255, 255) if active else (24, 28, 34))
        screen.blit(lbl, (trect.centerx - lbl.get_width() // 2, trect.centery - lbl.get_height() // 2))

    hovered_item = None
    for item, trect in tiles:
        hov = trect.collidepoint(mx, my)
        _draw_mc_slot(screen, trect, highlighted=hov)
        draw_item_icon(screen, item, trect.inflate(-10, -10))
        if hov:
            hovered_item = item

    # Footer navigation
    for brect, btxt in ((prev_rect, "< Prev"), (next_rect, "Next >")):
        hov = brect.collidepoint(mx, my)
        pygame.draw.rect(screen, (154, 160, 170) if hov else (126, 132, 142), brect)
        pygame.draw.rect(screen, (44, 48, 56), brect, 1)
        bs = SMALL.render(btxt, True, (24, 28, 34))
        screen.blit(bs, (brect.centerx - bs.get_width() // 2, brect.centery - bs.get_height() // 2))

    info_s = SMALL.render(f"Page {page + 1}/{pages} ({len(items)} items)", True, (36, 42, 50))
    screen.blit(info_s, (rect.centerx - info_s.get_width() // 2, rect.bottom - 22))
    return hovered_item


def _handle_creative_catalogue_click(rect: pygame.Rect, pos: tuple[int, int], button: int) -> bool:
    global creative_cat_selected, creative_cat_search, creative_cat_search_active, creative_cat_ui_page
    if not rect.collidepoint(pos):
        creative_cat_search_active = False
        return False
    items, pages, page, search_rect, clear_rect, tab_rects, tiles, prev_rect, next_rect = _creative_catalogue_metrics(rect)
    if search_rect.collidepoint(pos):
        creative_cat_search_active = True
        return True
    creative_cat_search_active = False
    if clear_rect.collidepoint(pos):
        creative_cat_search = ""
        creative_cat_ui_page = 0
        return True
    for cat, trect in tab_rects:
        if trect.collidepoint(pos):
            creative_cat_selected = cat
            creative_cat_ui_page = 0
            return True
    if prev_rect.collidepoint(pos):
        creative_cat_ui_page = (page - 1) % pages
        return True
    if next_rect.collidepoint(pos):
        creative_cat_ui_page = (page + 1) % pages
        return True
    for item, trect in tiles:
        if trect.collidepoint(pos):
            amt = 1 if button == 3 else max_stack_for(item)
            _grant_creative_item(item, amt)
            return True
    return True


def _draw_integrated_recipe_book(rect):
    if creative_mode:
        # In Creative Mode, the Recipe Book is replaced by the full Creative Catalogue above.
        _draw_mc_panel(screen, rect, fill=(174, 184, 192))
        screen.blit(FONT.render("CREATIVE MODE", True, (32, 44, 58)), (rect.x + 12, rect.y + 12))
        lines = [
            "Browse all blocks & items",
            "in the Creative Catalogue.",
            "",
            "Left-Click item: Full stack",
            "Right-Click item: Single item",
            "Click search box to filter",
            "F3: Return to Survival Mode",
        ]
        for li, ln in enumerate(lines):
            screen.blit(SMALL.render(ln, True, (42, 50, 62)), (rect.x + 12, rect.y + 38 + li * 15))
        return
    if settings.get("show_recipes", True):
        _draw_recipe_book_grid(rect)


def _draw_armor_slot_hint(surface, rect, slot_key):
    """Soft, low-contrast silhouettes identify empty armor slots without labels."""
    col = (84, 91, 88)
    hi = (126, 135, 128)
    cx, cy = rect.center
    if slot_key == "head":
        pygame.draw.rect(surface, col, (cx - 9, cy - 6, 18, 12))
        pygame.draw.rect(surface, hi, (cx - 7, cy - 5, 14, 2))
        pygame.draw.rect(surface, col, (cx - 11, cy - 2, 3, 7))
        pygame.draw.rect(surface, col, (cx + 8, cy - 2, 3, 7))
    elif slot_key == "chest":
        pygame.draw.rect(surface, col, (cx - 7, cy - 8, 14, 17))
        pygame.draw.rect(surface, hi, (cx - 5, cy - 6, 4, 11))
        pygame.draw.rect(surface, col, (cx - 11, cy - 6, 4, 8))
        pygame.draw.rect(surface, col, (cx + 7, cy - 6, 4, 8))
    elif slot_key == "legs":
        pygame.draw.rect(surface, col, (cx - 8, cy - 8, 7, 17))
        pygame.draw.rect(surface, col, (cx + 1, cy - 8, 7, 17))
        pygame.draw.rect(surface, hi, (cx - 6, cy - 6, 2, 10))
    elif slot_key == "feet":
        pygame.draw.rect(surface, col, (cx - 9, cy - 3, 8, 9))
        pygame.draw.rect(surface, col, (cx + 1, cy - 3, 8, 9))
        pygame.draw.rect(surface, hi, (cx - 7, cy - 2, 4, 2))
    return


def _draw_offhand_hint(surface, rect):
    cx, cy = rect.center
    pygame.draw.line(surface, (91, 70, 47), (cx - 2, cy + 8), (cx + 4, cy - 7), 4)
    pygame.draw.polygon(surface, (224, 171, 82), [(cx + 3, cy - 9), (cx + 8, cy - 3), (cx + 2, cy - 2), (cx, cy - 6)])
    pygame.draw.rect(surface, (246, 218, 135), (cx + 2, cy - 8, 3, 4))


def _draw_integrated_inventory_screen(layout):
    panel = layout["panel"]
    _draw_mc_panel(screen, panel, fill=(158, 170, 165))
    # Distinct work areas make the screen read as a deliberate game menu.
    section_fill = (137, 145, 145)
    section_edge = (67, 78, 78)
    sections = [
        pygame.Rect(32, 318, 356, 194),
        pygame.Rect(390, 70, 250, 226),
        pygame.Rect(390, 304, 250, 166),
        pygame.Rect(662, 70, 258, 270),
        pygame.Rect(646, 316, 274, 92),
    ]
    for area in sections:
        pygame.draw.rect(screen, (25, 34, 36), area.inflate(4, 4))
        pygame.draw.rect(screen, section_fill, area)
        pygame.draw.rect(screen, section_edge, area, 2)
        pygame.draw.line(screen, (220, 194, 139), (area.x + 3, area.y + 3), (area.right - 4, area.y + 3), 2)
        pygame.draw.line(screen, (93, 111, 105), (area.x + 3, area.bottom - 3), (area.right - 4, area.bottom - 3), 1)

    screen.blit(BIG.render("INVENTORY", True, (28, 38, 39)), (panel.x + 20, panel.y + 9))

    mx, my = pygame.mouse.get_pos()
    hovered_stack = None

    # Player preview uses the exact in-world avatar renderer, including worn armor.
    preview = layout["player_preview"]
    pygame.draw.rect(screen, (165, 159, 143), preview.inflate(12, 12))
    pygame.draw.rect(screen, (83, 76, 64), preview.inflate(12, 12), 2)
    preview_scale = 2.0  # 16x32 block-person sprite at 4px per pixel.
    preview_player_x = preview.centerx - PLAYER_W // 2
    preview_player_y = preview.centery + 64 - PLAYER_H
    _render_heroic_avatar_sprite(
        screen, preview_player_x, preview_player_y,
        1, 0.0, False, True, 0.0, 0.0, "idle", None, off_item=get_offhand_item(), scale=preview_scale,
    )

    # Armor slots use faint equipment silhouettes instead of four text labels.
    for key, rect in layout["armor_rects"].items():
        st = armor_slots.get(key)
        _draw_mc_slot(screen, rect, highlighted=rect.collidepoint(mx, my))
        if st is None:
            _draw_armor_slot_hint(screen, rect, key)
        _draw_slot_stack(screen, rect, st)
        if rect.collidepoint(mx, my) and st is not None:
            hovered_stack = st

    for idx, rect in enumerate(layout["equipped_slots"]):
        st = equipped_slots[idx]
        _draw_mc_slot(screen, rect, highlighted=rect.collidepoint(mx, my))
        _draw_slot_stack(screen, rect, st)
        if rect.collidepoint(mx, my) and st is not None:
            hovered_stack = st

    off_rect = layout["offhand_rect"]
    _draw_mc_slot(screen, off_rect, highlighted=off_rect.collidepoint(mx, my))
    if offhand_slot is None:
        _draw_offhand_hint(screen, off_rect)
    _draw_slot_stack(screen, off_rect, offhand_slot)
    if off_rect.collidepoint(mx, my) and offhand_slot is not None:
        hovered_stack = offhand_slot

    # Crafting grid and output remain in the same screen as all equipment.
    craft_title = "CRAFTING TABLE  •  3 x 3" if craft_grid_size == 3 else "HAND CRAFTING  •  2 x 2"
    screen.blit(FONT.render(craft_title, True, (35, 49, 47)), (402, 78))
    for idx, rect in enumerate(layout["craft_slots"]):
        st = craft_grid[idx] if idx < len(craft_grid) else None
        _draw_mc_slot(screen, rect, highlighted=rect.collidepoint(mx, my))
        _draw_slot_stack(screen, rect, st)
        if rect.collidepoint(mx, my) and st is not None:
            hovered_stack = st
    out_rect = layout["craft_output"]
    pygame.draw.polygon(screen, (110, 110, 110), [
        (out_rect.x - 28, out_rect.centery - 5), (out_rect.x - 14, out_rect.centery - 5),
        (out_rect.x - 14, out_rect.centery - 10), (out_rect.x - 5, out_rect.centery),
        (out_rect.x - 14, out_rect.centery + 10), (out_rect.x - 14, out_rect.centery + 5),
        (out_rect.x - 28, out_rect.centery + 5),
    ])
    _draw_mc_slot(screen, out_rect, highlighted=out_rect.collidepoint(mx, my), is_output=True)
    _draw_slot_stack(screen, out_rect, craft_output)
    if out_rect.collidepoint(mx, my) and craft_output is not None:
        hovered_stack = craft_output

    # Creative Mode shows the full categorized, searchable Creative Catalogue; Survival keeps the Recipe Book.
    creative_hover_item = None
    if creative_mode and layout.get("creative_rect") is not None:
        creative_hover_item = _draw_creative_catalogue(layout["creative_rect"])
    _draw_integrated_recipe_book(layout["recipe_rect"])

    screen.blit(FONT.render("BACKPACK", True, (35, 49, 47)), (42, 326))
    for idx, rect in enumerate(layout["inv_slots"]):
        st = inv_slots[idx]
        _draw_mc_slot(screen, rect, highlighted=rect.collidepoint(mx, my))
        _draw_slot_stack(screen, rect, st)
        if rect.collidepoint(mx, my) and st is not None:
            hovered_stack = st
    screen.blit(SMALL.render("QUICK ACCESS", True, (39, 54, 52)), (42, 462))
    for idx, rect in enumerate(layout["hotbar_slots"]):
        st = hotbar_stacks[idx]
        _draw_mc_slot(screen, rect, highlighted=(idx == selected_slot or rect.collidepoint(mx, my)))
        _draw_slot_stack(screen, rect, st, is_hotbar_index=idx)
        if rect.collidepoint(mx, my) and st is not None:
            hovered_stack = st

    screen.blit(SMALL.render("Drag items to recover or rearrange.  Page Up / Down changes tombstone pages.  E / Esc to close.", True, (67, 62, 53)), (panel.x + 20, panel.bottom - 20))
    if drag_stack is not None and drag_stack[1] > 0:
        _draw_slot_stack(screen, pygame.Rect(mx - 18, my - 18, 36, 36), drag_stack)
    elif creative_hover_item is not None:
        tip = f"{item_label(creative_hover_item)} (Click: Stack | R-Click: 1)"
        tip_surf = SMALL.render(tip, True, (255, 255, 255))
        tip_box = pygame.Rect(mx + 12, my - 24, tip_surf.get_width() + 10, tip_surf.get_height() + 6)
        pygame.draw.rect(screen, (25, 25, 30), tip_box)
        pygame.draw.rect(screen, (220, 220, 220), tip_box, 1)
        screen.blit(tip_surf, (tip_box.x + 5, tip_box.y + 3))
    elif hovered_stack is not None and hovered_stack[1] > 0:
        tip = item_label(hovered_stack[0])
        if is_tool_item(hovered_stack[0]):
            tip += f" ({ensure_tool_durability(hovered_stack[0])}/{TOOL_MAX_DURABILITY[hovered_stack[0]]})"
        tip_surf = SMALL.render(tip, True, (255, 255, 255))
        tip_box = pygame.Rect(mx + 12, my - 24, tip_surf.get_width() + 10, tip_surf.get_height() + 6)
        pygame.draw.rect(screen, (25, 25, 30), tip_box)
        pygame.draw.rect(screen, (220, 220, 220), tip_box, 1)
        screen.blit(tip_surf, (tip_box.x + 5, tip_box.y + 3))



def _draw_inventory_close_button(panel):
    """Minecraft-style square X close control for inventory/chest/furnace panels."""
    rr = pygame.Rect(panel.right - 34, panel.y + 8, 24, 24)
    mx, my = pygame.mouse.get_pos()
    hover = rr.collidepoint(mx, my)
    pygame.draw.rect(screen, (24, 24, 24), rr.inflate(3, 3))
    pygame.draw.rect(screen, (150, 58, 52) if hover else (112, 48, 45), rr)
    pygame.draw.rect(screen, (224, 208, 190), rr, 2)
    pygame.draw.line(screen, (255, 245, 230), (rr.x + 7, rr.y + 6), (rr.right - 7, rr.bottom - 6), 3)
    pygame.draw.line(screen, (255, 245, 230), (rr.right - 7, rr.y + 6), (rr.x + 7, rr.bottom - 6), 3)
    return rr

_INVENTORY_OVERLAY = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA).convert_alpha()
_INVENTORY_OVERLAY.fill((0, 0, 0, 145))


def draw_inventory_screen():
    screen.blit(_INVENTORY_OVERLAY, (0, 0))

    layout = get_ui_layout()
    if inventory_open and open_chest_pos is None and not furnace_open:
        _draw_integrated_inventory_screen(layout)
        _draw_inventory_close_button(layout["panel"])
        return
    panel = layout["panel"]
    _draw_mc_panel(screen, panel)

    for t_rect, t_label, t_key in [
        (layout["tab_main"], "Inventory", "main"),
        (layout["tab_eq"], "Equipped", "equipped"),
    ]:
        active = inv_active_tab == t_key
        pygame.draw.rect(screen, (224, 224, 224) if active else (152, 152, 152), t_rect)
        pygame.draw.rect(screen, (40, 40, 40), t_rect, 2 if active else 1)
        lbl = SMALL.render(t_label, True, (25, 25, 25))
        screen.blit(lbl, (t_rect.centerx - lbl.get_width() // 2, t_rect.centery - lbl.get_height() // 2))

    mx, my = pygame.mouse.get_pos()
    hovered_stack = None

    if inv_active_tab == "equipped":
        for idx, rect in enumerate(layout["equipped_slots"]):
            st = equipped_slots[idx]
            _draw_mc_slot(screen, rect, highlighted=rect.collidepoint(mx, my))
            _draw_slot_stack(screen, rect, st)
            if rect.collidepoint(mx, my) and st is not None:
                hovered_stack = st
    elif open_chest_pos is not None:
        is_grave = block_at(open_chest_pos[0], open_chest_pos[1]) == TOMBSTONE
        screen.blit(FONT.render("Tombstone — Recover Your Items" if is_grave else "Chest", True, (40, 40, 40)), (layout["grid_x"], panel.y + 20))
        c_slots = get_chest_slots(open_chest_pos[0], open_chest_pos[1])
        chest_offset = tombstone_page * 54 if is_grave else 0
        for idx, rect in enumerate(layout["chest_slots"]):
            slot_idx = idx + chest_offset
            st = c_slots[slot_idx] if slot_idx < len(c_slots) else None
            _draw_mc_slot(screen, rect, highlighted=rect.collidepoint(mx, my))
            _draw_slot_stack(screen, rect, st)
            if rect.collidepoint(mx, my) and st is not None:
                hovered_stack = st
        if is_grave:
            pages = max(1, math.ceil(len(c_slots) / 54))
            page_lbl = SMALL.render(f"Tombstone page {tombstone_page + 1}/{pages}  (Page Up / Page Down)", True, (48, 48, 48))
            screen.blit(page_lbl, (panel.centerx - page_lbl.get_width() // 2, panel.y + 282))
            screen.blit(SMALL.render("BACKPACK", True, (45, 48, 46)), (layout["grid_x"], layout["inv_top_y"] - 16))
            for idx, rect in enumerate(layout["inv_slots"]):
                st = inv_slots[idx]
                _draw_mc_slot(screen, rect, highlighted=rect.collidepoint(mx, my))
                _draw_slot_stack(screen, rect, st)
                if rect.collidepoint(mx, my) and st is not None:
                    hovered_stack = st
            for idx, rect in enumerate(layout["hotbar_slots"]):
                st = hotbar_stacks[idx]
                _draw_mc_slot(screen, rect, highlighted=(idx == selected_slot or rect.collidepoint(mx, my)))
                _draw_slot_stack(screen, rect, st, is_hotbar_index=idx)
                if rect.collidepoint(mx, my) and st is not None:
                    hovered_stack = st
    elif furnace_open:
        screen.blit(FONT.render("Furnace", True, (40, 40, 40)), (layout["grid_x"], panel.y + 26))
        in_r, fl_r, out_r = layout["furnace_input"], layout["furnace_fuel"], layout["furnace_output"]
        ar_r, fm_r = layout["furnace_arrow"], layout["furnace_flame"]
        _draw_mc_slot(screen, in_r, highlighted=in_r.collidepoint(mx, my))
        _draw_mc_slot(screen, fl_r, highlighted=fl_r.collidepoint(mx, my))
        _draw_mc_slot(screen, out_r, highlighted=out_r.collidepoint(mx, my), is_output=True)
        _draw_slot_stack(screen, in_r, furnace_state.get("input"))
        _draw_slot_stack(screen, fl_r, furnace_state.get("fuel"))
        _draw_slot_stack(screen, out_r, furnace_state.get("output"))
        if in_r.collidepoint(mx, my) and furnace_state.get("input"):
            hovered_stack = furnace_state["input"]
        elif fl_r.collidepoint(mx, my) and furnace_state.get("fuel"):
            hovered_stack = furnace_state["fuel"]
        elif out_r.collidepoint(mx, my) and furnace_state.get("output"):
            hovered_stack = furnace_state["output"]

        pygame.draw.rect(screen, (95, 95, 95), fm_r)
        if furnace_state["burn_left"] > 0 and furnace_state["burn_max"] > 0:
            ratio = max(0.0, min(1.0, furnace_state["burn_left"] / furnace_state["burn_max"]))
            fh = int(fm_r.height * ratio)
            pygame.draw.rect(screen, (245, 140, 35), (fm_r.x, fm_r.bottom - fh, fm_r.width, fh))

        pygame.draw.rect(screen, (125, 125, 125), ar_r)
        prog = max(0.0, min(1.0, furnace_state.get("progress", 0.0)))
        pygame.draw.rect(screen, (95, 210, 95), (ar_r.x, ar_r.y, int(ar_r.width * prog), ar_r.height))
        screen.blit(SMALL.render("Smelt ->", True, (25, 25, 25)), (ar_r.x - 4, ar_r.y + 2))
    else:
        title_txt = "Crafting Table (3x3)" if craft_grid_size == 3 else "Crafting (2x2)"
        screen.blit(FONT.render(title_txt, True, (40, 40, 40)), (layout["grid_x"], panel.y + 26))
        for idx, rect in enumerate(layout["craft_slots"]):
            st = craft_grid[idx] if idx < len(craft_grid) else None
            _draw_mc_slot(screen, rect, highlighted=rect.collidepoint(mx, my))
            _draw_slot_stack(screen, rect, st)
            if rect.collidepoint(mx, my) and st is not None:
                hovered_stack = st
        out_rect = layout["craft_output"]
        if out_rect is not None:
            pygame.draw.polygon(screen, (110, 110, 110), [
                (out_rect.x - 36, out_rect.centery - 5),
                (out_rect.x - 20, out_rect.centery - 5),
                (out_rect.x - 20, out_rect.centery - 11),
                (out_rect.x - 10, out_rect.centery),
                (out_rect.x - 20, out_rect.centery + 11),
                (out_rect.x - 20, out_rect.centery + 5),
                (out_rect.x - 36, out_rect.centery + 5),
            ])
            _draw_mc_slot(screen, out_rect, highlighted=out_rect.collidepoint(mx, my), is_output=True)
            _draw_slot_stack(screen, out_rect, craft_output)
            if out_rect.collidepoint(mx, my) and craft_output is not None:
                hovered_stack = craft_output

    screen.blit(FONT.render("Inventory", True, (40, 40, 40)), (layout["grid_x"], layout["inv_top_y"] - 22))
    for idx, rect in enumerate(layout["inv_slots"]):
        st = inv_slots[idx]
        _draw_mc_slot(screen, rect, highlighted=rect.collidepoint(mx, my))
        _draw_slot_stack(screen, rect, st)
        if rect.collidepoint(mx, my) and st is not None:
            hovered_stack = st

    for idx, rect in enumerate(layout["hotbar_slots"]):
        st = hotbar_stacks[idx]
        _draw_mc_slot(screen, rect, highlighted=(idx == selected_slot or rect.collidepoint(mx, my)))
        _draw_slot_stack(screen, rect, st, is_hotbar_index=idx)
        if rect.collidepoint(mx, my) and st is not None:
            hovered_stack = st

    _draw_recipe_book_sidebar(panel)

    if drag_stack is not None and drag_stack[1] > 0:
        d_rect = pygame.Rect(mx - 18, my - 18, 36, 36)
        _draw_slot_stack(screen, d_rect, drag_stack)
    elif hovered_stack is not None and hovered_stack[1] > 0:
        tip = item_label(hovered_stack[0])
        if is_tool_item(hovered_stack[0]):
            tip += f" ({ensure_tool_durability(hovered_stack[0])}/{TOOL_MAX_DURABILITY[hovered_stack[0]]})"
        tip_surf = SMALL.render(tip, True, (255, 255, 255))
        tip_box = pygame.Rect(mx + 12, my - 24, tip_surf.get_width() + 10, tip_surf.get_height() + 6)
        pygame.draw.rect(screen, (25, 25, 30), tip_box)
        pygame.draw.rect(screen, (220, 220, 220), tip_box, 1)
        screen.blit(tip_surf, (tip_box.x + 5, tip_box.y + 3))
    _draw_inventory_close_button(panel)


def get_pause_menu_layout():
    w, h = 472, 476
    x = (SCREEN_W - w) // 2
    y = (SCREEN_H - h) // 2
    panel = pygame.Rect(x, y, w, h)
    resume_btn = pygame.Rect(x + 36, y + 56, 176, 36)
    save_btn = pygame.Rect(x + 228, y + 56, 176, 36)
    load_btn = pygame.Rect(x + 36, y + 100, 176, 34)
    new_btn = pygame.Rect(x + 228, y + 100, 176, 34)
    toggles = [
        ("auto_save", f"Auto-Save: {'ON' if settings['auto_save'] else 'OFF'}", pygame.Rect(x + 36, y + 150, 176, 32)),
        ("sound_enabled", f"Sound FX: {'ON' if settings['sound_enabled'] else 'OFF'}", pygame.Rect(x + 228, y + 150, 176, 32)),
        ("music_enabled", f"Music: {'ON' if settings['music_enabled'] else 'OFF'}", pygame.Rect(x + 36, y + 190, 176, 32)),
        ("show_recipes", f"Recipes: {'ON' if settings['show_recipes'] else 'OFF'}", pygame.Rect(x + 228, y + 190, 176, 32)),
        ("day_cycle", f"Day Cycle: {'ON' if settings['day_cycle'] else 'OFF'}", pygame.Rect(x + 36, y + 230, 176, 32)),
        ("weather_enabled", f"Weather: {'ON' if settings['weather_enabled'] else 'OFF'}", pygame.Rect(x + 228, y + 230, 176, 32)),
        ("show_minimap", f"Minimap: {'ON' if settings.get('show_minimap', True) else 'OFF'}", pygame.Rect(x + 36, y + 268, 176, 30)),
        ("hardcore", f"Hardcore: {'ON' if settings.get('hardcore', False) else 'OFF'}", pygame.Rect(x + 228, y + 268, 176, 30)),
    ]
    vol_btn = pygame.Rect(x + 36, y + 304, 368, 26)
    interval_btn = pygame.Rect(x + 36, y + 336, 368, 26)
    quit_btn = pygame.Rect(x + 120, y + 372, 200, 34)
    return {
        "panel": panel, "resume": resume_btn, "save": save_btn,
        "load": load_btn, "new": new_btn, "toggles": toggles,
        "music_vol": vol_btn, "interval": interval_btn, "quit": quit_btn,
    }


def draw_pause_menu():
    global _pause_close_rect
    overlay = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
    overlay.fill((0, 0, 0, 165))
    screen.blit(overlay, (0, 0))
    lay = get_pause_menu_layout()
    panel = lay["panel"]
    _draw_mc_panel(screen, panel)
    title = BIG.render("GAME PAUSED", True, (35, 35, 35))
    screen.blit(title, (panel.centerx - title.get_width() // 2, panel.y + 12))
    _pause_close_rect = pygame.Rect(panel.right - 35, panel.y + 7, 25, 25)
    pygame.draw.rect(screen, (76, 47, 37), _pause_close_rect)
    pygame.draw.rect(screen, (220, 194, 155), _pause_close_rect, 2)
    close_lbl = SMALL.render("X", True, (250, 229, 195))
    screen.blit(close_lbl, (_pause_close_rect.centerx-close_lbl.get_width()//2,
                            _pause_close_rect.centery-close_lbl.get_height()//2))
    mx, my = pygame.mouse.get_pos()

    for key, rect, label, fill in [
        ("resume", lay["resume"], "Resume Game", (125, 195, 125)),
        ("save", lay["save"], "Save World", (185, 185, 215)),
        ("load", lay["load"], "Load World", (195, 195, 195)),
        ("new", lay["new"], "New World", (215, 185, 155)),
        ("music_vol", lay["music_vol"], f"Music Volume: {int(round(float(settings.get('music_volume', 0.42)) * 100))}% (Click to cycle)", (176, 186, 198)),
        ("interval", lay["interval"], f"Auto-Save Interval: {int(settings['auto_save_interval'])}s (Click to cycle)", (178, 178, 178)),
        ("quit", lay["quit"], "Save & Quit", (215, 125, 125)),
    ]:
        hover = rect.collidepoint(mx, my)
        col = tuple(min(255, c + 22) for c in fill) if hover else fill
        pygame.draw.rect(screen, col, rect)
        pygame.draw.rect(screen, (35, 35, 35), rect, 2)
        lbl = SMALL.render(label, True, (20, 20, 20)) if key in ("interval", "music_vol") else FONT.render(label, True, (20, 20, 20))
        screen.blit(lbl, (rect.centerx - lbl.get_width() // 2, rect.centery - lbl.get_height() // 2))

    for _, text, rect in lay["toggles"]:
        hover = rect.collidepoint(mx, my)
        pygame.draw.rect(screen, (218, 218, 218) if hover else (175, 175, 175), rect)
        pygame.draw.rect(screen, (45, 45, 45), rect, 2)
        lbl = SMALL.render(text, True, (25, 25, 25))
        screen.blit(lbl, (rect.centerx - lbl.get_width() // 2, rect.centery - lbl.get_height() // 2))

    hint = SMALL.render("Esc to Resume  |  F5 Quick Save  |  F9 Quick Load", True, (55, 55, 55))
    screen.blit(hint, (panel.centerx - hint.get_width() // 2, panel.bottom - 24))


def _draw_start_preview_avatar(target_surface, cx, cy, t_sec):
    s16 = pygame.Surface((14, 22), pygame.SRCALPHA)

    def px(gx, gy, col):
        if 0 <= gx < 14 and 0 <= gy < 22:
            s16.set_at((gx, gy), col)

    def box(gx, gy, gw, gh, col):
        for yy in range(gy, gy + gh):
            for xx in range(gx, gx + gw):
                px(xx, yy, col)

    bob = -1 if int(t_sec * 2.2) % 2 == 0 else 0
    hy = 1 + bob
    box(4, hy, 6, 5, (196, 144, 102))
    box(4, hy, 6, 1, (228, 178, 134))
    box(4, hy + 4, 6, 1, (158, 108, 74))
    box(3, hy, 7, 2, (104, 66, 36))
    box(3, hy + 1, 2, 3, (72, 44, 24))
    box(7, hy + 2, 1, 2, (248, 248, 252))
    px(7, hy + 3, (46, 40, 108))
    box(9, hy + 2, 1, 2, (248, 248, 252))
    px(9, hy + 3, (46, 40, 108))

    ty = 7 + bob
    box(4, ty, 6, 6, (16, 132, 140))
    box(4, ty, 6, 1, (42, 178, 180))
    box(4, ty + 5, 6, 1, (94, 62, 34))

    ly = ty + 6
    box(5, ly, 2, 7, (44, 58, 124))
    px(5, ly, (66, 84, 166))
    box(5, ly + 5, 3, 2, (56, 38, 24))
    box(7, ly, 2, 7, (44, 58, 124))
    px(7, ly, (66, 84, 166))
    box(7, ly + 5, 3, 2, (56, 38, 24))

    box(6, ty + 1, 2, 5, (16, 132, 140))
    box(6, ty + 5, 2, 2, (196, 144, 102))
    _finalize_pixel_sprite(s16, target_surface, cx - 21, cy - 33, scale=3, flip_x=False)


def draw_start_menu():
    """V87 title screen: one coherent Everdeep palette and a readable world vignette."""
    screen.fill((24, 34, 47))
    # Twilight sky gradient, matching the game's underground slate and warm torch palette.
    for yy in range(0, SCREEN_H, 4):
        t = yy / max(1, SCREEN_H)
        col = (int(31 + 29*t), int(48 + 27*t), int(68 + 18*t))
        pygame.draw.rect(screen, col, (0, yy, SCREEN_W, 4))
    # Small, static stars and distant mountain silhouettes.
    for sx, sy, r in ((510,55,2),(570,92,1),(650,43,2),(735,80,1),(825,48,2),(900,105,1),(770,145,1)):
        pygame.draw.rect(screen, (190, 204, 195), (sx, sy, r+1, r+1))
    pygame.draw.polygon(screen, (48, 65, 76), ((360,390),(500,205),(620,390)))
    pygame.draw.polygon(screen, (40, 57, 68), ((510,390),(710,170),(900,390)))
    pygame.draw.polygon(screen, (61, 78, 84), ((700,390),(850,245),(1010,390)))
    pygame.draw.polygon(screen, (119, 130, 119), ((500,205),(476,238),(523,228)))
    pygame.draw.polygon(screen, (124, 132, 120), ((710,170),(680,207),(731,197)))
    # A warm horizon glow behind the terrain.
    pygame.draw.ellipse(screen, (104, 105, 82), (555, 270, 310, 105))
    ground_y = 442
    grass_tex, dirt_tex, stone_tex = block_texture(GRASS), block_texture(DIRT), block_texture(STONE)
    wood_tex, leaves_tex, water_tex = block_texture(WOOD), block_texture(LEAVES), block_texture(WATER)
    # Uneven, grounded terrain uses the exact in-game block textures.
    for bx in range(390, SCREEN_W, TILE):
        top = ground_y + (-TILE if 700 < bx < 790 else (TILE//2 if bx > 890 else 0))
        screen.blit(grass_tex, (bx, top))
        for depth in range(1, 4):
            screen.blit(dirt_tex if depth < 3 else stone_tex, (bx, top + depth*TILE))
    # Small stream cutting into the terrain.
    stream_x = 610
    for i in range(3):
        screen.blit(water_tex, (stream_x + i*TILE, ground_y + 5))
    pygame.draw.line(screen, (171, 222, 231), (stream_x, ground_y + 7), (stream_x + TILE*3, ground_y + 7), 2)
    # Keep the title vignette focused on the landscape and player; no house preview.
    # A grounded old tree silhouette, no floating scenery.
    tree_x = 835
    for yy in range(ground_y - TILE*3, ground_y, TILE):
        screen.blit(wood_tex, (tree_x, yy))
    for ox, oy in ((-TILE, -TILE*3),(0,-TILE*4),(TILE,-TILE*3),(-TILE//2,-TILE*2),(TILE//2,-TILE*2)):
        screen.blit(leaves_tex, (tree_x + ox, ground_y + oy))
    # Foreground grass and stone silhouette anchors the scene.
    pygame.draw.rect(screen, (29, 43, 40), (390, ground_y + TILE*4, SCREEN_W-390, SCREEN_H-ground_y-TILE*4))
    for fx in (455, 560, 930):
        pygame.draw.line(screen, (67, 119, 73), (fx, ground_y), (fx, ground_y-12), 2)
        pygame.draw.rect(screen, (192, 144, 92), (fx-3, ground_y-17, 6, 6))
    # The character preview stands on the actual terrain line.
    _draw_start_preview_avatar(screen, 735, ground_y - TILE - 34, pygame.time.get_ticks()/1000.0)

    # Main parchment-and-dark-wood panel: same warm accents as chests and menus.
    panel = pygame.Rect(38, 38, 365, 558)
    pygame.draw.rect(screen, (12, 17, 22), panel.inflate(10,10))
    pygame.draw.rect(screen, (66, 49, 37), panel)
    pygame.draw.rect(screen, (132, 97, 61), panel.inflate(-8,-8), 3)
    pygame.draw.rect(screen, (35, 43, 48), panel.inflate(-18,-18), 2)
    # Pixel-styled wordmark with warm highlight and dark depth.
    logo = BIG.render("EVERDEEP", True, (231, 211, 163))
    logo_shadow = BIG.render("EVERDEEP", True, (25, 26, 26))
    lx = panel.centerx - logo.get_width()//2
    ly = 76
    screen.blit(logo_shadow, (lx+4,ly+5))
    screen.blit(logo, (lx,ly))
    pygame.draw.line(screen, (168, 126, 75), (panel.x+38, 134), (panel.right-38, 134), 2)
    tagline = SMALL.render("A WORLD BENEATH THE SURFACE", True, (197, 184, 151))
    screen.blit(tagline, (panel.centerx-tagline.get_width()//2, 145))
    sub = SMALL.render("DIG  •  BUILD  •  DISCOVER", True, (137, 164, 150))
    screen.blit(sub, (panel.centerx-sub.get_width()//2, 168))

    cx = panel.centerx
    start_btn = pygame.Rect(cx-132, 218, 264, 48)
    load_btn = pygame.Rect(cx-132, 276, 264, 40)
    settings_btn = pygame.Rect(cx-132, 326, 264, 40)
    export_btn = pygame.Rect(cx-132, 376, 127, 34)
    import_btn = pygame.Rect(cx+5, 376, 127, 34)
    mode_btn = pygame.Rect(cx-132, 420, 264, 36)
    mx, my = pygame.mouse.get_pos()
    buttons = [(start_btn,"ENTER WORLD",(113,143,112)),
               (load_btn,"CONTINUE" if SAVE_FILE.exists() else "NO SAVED WORLD",(103,111,105)),
               (settings_btn,"OPTIONS",(103,111,105)),
               (export_btn,"EXPORT",(91,103,100)),
               (import_btn,"IMPORT",(91,103,100)),
               (mode_btn,f"MODE  •  {start_menu_mode.upper()}",(91,103,100))]
    for rect,label,base in buttons:
        hover=rect.collidepoint(mx,my)
        face=tuple(min(255,c+(15 if hover else 0)) for c in base)
        pygame.draw.rect(screen,(16,20,22),rect.inflate(5,5))
        pygame.draw.rect(screen,(39,43,42),rect)
        pygame.draw.rect(screen,face,rect.inflate(-4,-4))
        pygame.draw.line(screen,(188,177,145),(rect.x+3,rect.y+3),(rect.right-4,rect.y+3),2)
        pygame.draw.line(screen,(54,57,50),(rect.x+3,rect.bottom-3),(rect.right-4,rect.bottom-3),2)
        lbl=FONT.render(label,True,(239,229,202))
        screen.blit(lbl,(rect.centerx-lbl.get_width()//2,rect.centery-lbl.get_height()//2))
    # Small version / controls note in the panel footer.
    footer = SMALL.render("EXPLORE AT YOUR OWN PACE", True, (150, 157, 139))
    screen.blit(footer,(panel.centerx-footer.get_width()//2,478))
    version_label = SMALL.render("EVERDEEP  •  V87", True, (185, 183, 160))
    screen.blit(version_label,(panel.centerx-version_label.get_width()//2,525))

    # One avatar skin is currently available, so no inactive skin arrows are shown.

    if start_menu_settings_open:
        settings_panel = pygame.Rect(SCREEN_W//2-230, 356, 460, 260)
        _draw_mc_panel(screen, settings_panel, fill=(75, 79, 72))
        title_s = FONT.render("WORLD SETTINGS", True, (238, 223, 190))
        screen.blit(title_s,(settings_panel.centerx-title_s.get_width()//2,settings_panel.y+12))
        setting_rows=[("sound_enabled","Sound effects"),("music_enabled","Music"),("day_cycle","Day / night cycle"),("weather_enabled","Weather"),("show_recipes","Recipe book"),("show_minimap","Minimap"),("auto_save","Auto-save"),("music_volume","Music Vol")]
        for idx,(key,label) in enumerate(setting_rows):
            col,row=idx%2,idx//2
            rr=pygame.Rect(settings_panel.x+22+col*212,settings_panel.y+44+row*42,196,34)
            hover=rr.collidepoint(mx,my)
            if key=="music_volume":
                pct=int(round(float(settings.get("music_volume",0.42))*100))
                pygame.draw.rect(screen,(88,118,142),rr)
                pygame.draw.rect(screen,(226,210,166) if hover else (45,54,56),rr,2)
                label_s=SMALL.render(f"Music Volume: {pct}%",True,(247,246,231))
            else:
                pygame.draw.rect(screen,(91,133,119) if settings.get(key,True) else (90,94,100),rr)
                pygame.draw.rect(screen,(226,210,166) if hover else (45,54,56),rr,2)
                label_s=SMALL.render(f"{label}: {'ON' if settings.get(key,True) else 'OFF'}",True,(247,246,231))
            screen.blit(label_s,(rr.centerx-label_s.get_width()//2,rr.centery-label_s.get_height()//2))
        back=pygame.Rect(settings_panel.centerx-70,settings_panel.bottom-34,140,26)
        pygame.draw.rect(screen,(183,146,91),back)
        pygame.draw.rect(screen,(49,43,35),back,2)
        back_s=SMALL.render("Back",True,(28,29,28))
        screen.blit(back_s,(back.centerx-back_s.get_width()//2,back.centery-back_s.get_height()//2))
    return start_btn,load_btn,settings_btn,export_btn,import_btn,mode_btn


def _draw_hud_heart(target, x, y, state):
    """Draw a crisp pixel heart. state is full, half, or empty."""
    pattern = ("01100110", "11111111", "11111111", "01111110", "00111100", "00011000")
    scale = 2
    for row, line in enumerate(pattern):
        for col, bit in enumerate(line):
            if bit != "1":
                continue
            if state == "full":
                color = (224, 55, 67) if row < 3 else (183, 35, 51)
            elif state == "half":
                color = ((224, 55, 67) if col < 4 else (76, 48, 57)) if row < 3 else ((183, 35, 51) if col < 4 else (58, 42, 49))
            else:
                color = (66, 48, 55) if row < 3 else (49, 39, 47)
            pygame.draw.rect(target, color, (x + col * scale, y + row * scale, scale, scale))
    # Tiny glint makes the icon legible against bright scenes.
    if state != "empty":
        pygame.draw.rect(target, (255, 166, 160), (x + 4, y + 2, 4, 2))


def _draw_hud_hunger(target, x, y, state):
    """Draw a small pixel-art drumstick for the hunger meter."""
    pattern = ("00111100", "01111110", "11111111", "11111110", "01111100", "00111000", "00011000")
    scale = 2
    for row, line in enumerate(pattern):
        for col, bit in enumerate(line):
            if bit != "1":
                continue
            if state == "full":
                color = (191, 112, 55) if row < 5 else (226, 207, 166)
            elif state == "half":
                color = ((191, 112, 55) if col < 4 else (73, 59, 48)) if row < 5 else (226, 207, 166) if col < 4 else (76, 67, 57)
            else:
                color = (74, 62, 52) if row < 5 else (89, 79, 67)
            pygame.draw.rect(target, color, (x + col * scale, y + row * scale, scale, scale))
    if state != "empty":
        pygame.draw.rect(target, (239, 173, 106), (x + 6, y + 4, 4, 2))


def get_hud_hotbar_rects():
    slot_w, gap = 46, 6
    total_slots = HOTBAR_SLOTS + 1  # 8 usable item slots + 1 dedicated Minecraft-style inventory button
    total_w = total_slots * slot_w + (total_slots - 1) * gap
    start_x = (SCREEN_W - total_w) // 2
    y = SCREEN_H - slot_w - 12
    slot_rects = [pygame.Rect(start_x + i * (slot_w + gap), y, slot_w, slot_w) for i in range(HOTBAR_SLOTS)]
    inv_btn_rect = pygame.Rect(start_x + HOTBAR_SLOTS * (slot_w + gap), y, slot_w, slot_w)
    return slot_rects, inv_btn_rect, start_x, y, total_w, slot_w


def _draw_hud_inventory_button(rect: pygame.Rect):
    mx, my = pygame.mouse.get_pos()
    hovered = rect.collidepoint(mx, my)
    is_open = inventory_open or furnace_open
    # Minecraft-style recessed stone/slate inventory button with crisp 3-dot ("...") emblem
    bg_col = (74, 86, 78) if is_open else ((64, 68, 76) if hovered else (46, 48, 56))
    border_col = (250, 236, 134) if (is_open or hovered) else (132, 136, 148)
    pygame.draw.rect(screen, (22, 24, 28), rect.inflate(2, 2))
    pygame.draw.rect(screen, bg_col, rect)
    # Classic Minecraft button bevel highlights
    pygame.draw.line(screen, (158, 162, 174), (rect.x + 2, rect.y + 2), (rect.right - 3, rect.y + 2), 2)
    pygame.draw.line(screen, (158, 162, 174), (rect.x + 2, rect.y + 2), (rect.x + 2, rect.bottom - 3), 2)
    pygame.draw.line(screen, (26, 28, 34), (rect.x + 2, rect.bottom - 3), (rect.right - 3, rect.bottom - 3), 2)
    pygame.draw.line(screen, (26, 28, 34), (rect.right - 3, rect.y + 2), (rect.right - 3, rect.bottom - 3), 2)
    pygame.draw.rect(screen, border_col, rect, 2 if (is_open or hovered) else 1)
    # Three crisp square pixel dots centered in the button (iconic Minecraft inventory ellipsis)
    dot_y = rect.centery - 2
    for dx in (-11, -2, 7):
        pygame.draw.rect(screen, (20, 22, 26), (rect.centerx + dx - 1, dot_y - 1, 6, 6))
        pygame.draw.rect(screen, (242, 244, 248), (rect.centerx + dx, dot_y, 4, 4))
    inv_tag = SMALL.render("E", True, (215, 222, 230))
    screen.blit(inv_tag, (rect.x + 4, rect.y + 2))


_death_respawn_rect = pygame.Rect(0, 0, 0, 0)
_death_save_rect = pygame.Rect(0, 0, 0, 0)

def enter_structure_interior(facade):
    """Enter a persistent, repairable home interior."""
    global interior_state
    if interior_state is not None or not isinstance(facade, dict):
        return
    level = max(0, min(2, int(facade.get("level", 0) or 0)))
    interior_state = {
        "id": str(facade.get("id", "facade")),
        "title": str(facade.get("title", "Old House")),
        "style": str(facade.get("style", "wood")),
        "loot": list(facade.get("loot", [])),
        "player_x": 6.0, "player_y": 6.0,
        "claimed": str(facade.get("id", "facade")) in structure_loot_claimed,
        "room_w": 13 + level * 2, "room_h": 9 + level,
        "level": level, "repaired": bool(facade.get("repaired", False)),
        "remodel": max(0, min(2, int(facade.get("remodel", 0) or 0))),
    }
    play_sound("place")
    say("This place could become a home. Explore it, open the chest, and make it yours.", 4.0)


def _get_active_facade():
    if interior_state is None:
        return None
    return next((f for f in generated_facades if f.get("id") == interior_state.get("id")), None)


def exit_structure_interior():
    global interior_state
    if interior_state is not None:
        title = interior_state.get("title", "house")
        interior_state = None
        say(f"Returned outside {title}.", 2.0)


def _interior_furniture_rects(state):
    obstacles = [
        pygame.Rect(1.4, 1.2, 2.1, 2.2),  # bed
        pygame.Rect(5.0, 1.4, 2.1, 1.1),  # work table
        pygame.Rect(9.2, 1.2, 1.8, 2.0),  # cabinet
        pygame.Rect(3.2, 5.6, 1.8, 0.9),  # bench
    ]
    if int(state.get("level", 0)) >= 1:
        obstacles.extend([pygame.Rect(14.2, 2.0, 1.4, 1.8)])
    if int(state.get("level", 0)) >= 2:
        obstacles.extend([pygame.Rect(14.0, 7.0, 1.8, 1.0)])
    return obstacles


def _draw_interior_avatar(center_x, ground_y, moving=False, phase=0.0):
    """Draw the player from above in the same blocky palette as the outdoor sprite."""
    sw, sh, scale = 16, 24, 3
    sprite = pygame.Surface((sw, sh), pygame.SRCALPHA)

    def px(x, y, col):
        if 0 <= x < sw and 0 <= y < sh:
            sprite.set_at((x, y), col)

    def box(x, y, w, h, col):
        pygame.draw.rect(sprite, col, (x, y, w, h))

    outline = (39, 31, 27)
    skin_hi, skin_mid, skin_lo = (238, 197, 158), (207, 157, 119), (151, 101, 75)
    hair_hi, hair_mid, hair_lo = (127, 86, 52), (82, 53, 35), (48, 34, 27)
    shirt_hi, shirt_mid, shirt_lo = (116, 171, 193), (66, 126, 157), (39, 78, 111)
    pants_hi, pants_mid, pants_lo = (104, 126, 170), (60, 80, 130), (37, 49, 88)
    boot = (66, 48, 37)

    # Head and hair: face points toward the bottom of the room, crown at the top.
    box(3, 0, 10, 1, outline); box(2, 1, 12, 7, outline)
    box(3, 1, 10, 6, hair_mid); box(4, 1, 8, 2, hair_hi)
    box(3, 4, 2, 3, hair_lo); box(11, 4, 2, 3, hair_lo)
    box(4, 5, 8, 3, skin_mid); box(5, 5, 6, 1, skin_hi)
    px(5, 6, (42, 67, 91)); px(10, 6, (42, 67, 91))
    box(6, 7, 4, 1, skin_lo)

    # Shoulders, arms and torso retain the familiar blue tunic silhouette.
    box(2, 9, 12, 8, outline)
    box(3, 9, 10, 7, shirt_mid); box(4, 9, 8, 2, shirt_hi)
    box(3, 11, 2, 4, shirt_hi); box(11, 11, 2, 4, shirt_lo)
    box(4, 15, 8, 2, (91, 62, 43))
    arm_shift = (1 if moving and math.sin(phase) > 0 else -1) if moving else 0
    box(1, 10 + arm_shift, 2, 5, skin_mid)
    box(13, 10 - arm_shift, 2, 5, skin_mid)
    px(1, 10 + arm_shift, skin_hi); px(14, 10 - arm_shift, skin_hi)

    # Two separated trouser legs and boots make the grounded direction obvious.
    leg_shift = 1 if moving and math.sin(phase) > 0 else 0
    box(3, 17, 4, 4, pants_mid); box(9, 17, 4, 4, pants_mid)
    box(3, 17, 1, 3, pants_hi); box(9, 17, 1, 3, pants_hi)
    if moving:
        box(3, 20, 4, 1, pants_lo); box(9, 20, 4, 1, pants_lo)
    box(3 + leg_shift, 21, 4, 2, boot); box(9 - leg_shift, 21, 4, 2, boot)
    box(4 + leg_shift, 21, 2, 1, (111, 79, 55)); box(10 - leg_shift, 21, 2, 1, (111, 79, 55))

    # Worn armor recolors the same body regions used by the outdoor character.
    head_item = armor_slots.get("head")
    chest_item = armor_slots.get("chest")
    legs_item = armor_slots.get("legs")
    feet_item = armor_slots.get("feet")
    hp = _armor_palette(head_item[0] if head_item else None)
    cp = _armor_palette(chest_item[0] if chest_item else None)
    lp = _armor_palette(legs_item[0] if legs_item else None)
    fp = _armor_palette(feet_item[0] if feet_item else None)
    if hp:
        box(3, 1, 10, 2, hp[0]); box(2, 3, 2, 4, hp[1]); box(12, 3, 2, 4, hp[2])
        box(5, 3, 6, 2, hp[1])
    if cp:
        box(3, 9, 10, 7, cp[1]); box(4, 9, 8, 2, cp[0]); box(3, 14, 10, 2, cp[2])
        box(1, 10 + arm_shift, 2, 4, cp[1]); box(13, 10 - arm_shift, 2, 4, cp[1])
    if lp:
        box(3, 17, 4, 4, lp[1]); box(9, 17, 4, 4, lp[1])
        box(3, 17, 4, 1, lp[0]); box(9, 17, 4, 1, lp[0])
    if fp:
        box(3 + leg_shift, 21, 4, 2, fp[1]); box(9 - leg_shift, 21, 4, 2, fp[1])
        box(3 + leg_shift, 21, 4, 1, fp[0]); box(9 - leg_shift, 21, 4, 1, fp[0])

    # Pixel outline around the silhouette, preserving crisp nearest-neighbour edges.
    opaque = {(x, y) for y in range(sh) for x in range(sw) if sprite.get_at((x, y)).a > 0}
    for x, y in list(opaque):
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < sw and 0 <= ny < sh and (nx, ny) not in opaque:
                sprite.set_at((nx, ny), (*outline, 255))

    dest = pygame.transform.scale(sprite, (sw * scale, sh * scale))
    shadow = pygame.Rect(center_x - 22, ground_y - 8, 44, 12)
    pygame.draw.ellipse(screen, (35, 29, 25), shadow)
    sprite_x, sprite_y = center_x - dest.get_width() // 2, ground_y - dest.get_height()
    screen.blit(dest, (sprite_x, sprite_y))

    # Keep carried equipment attached to the hands, as it is in the outdoor sprite.
    held_item = HOTBAR[selected_slot] if 0 <= selected_slot < len(HOTBAR) else None
    off_item = get_offhand_item()
    for item, ix, iy, icon_size in (
        (off_item, center_x - 29, ground_y - 47, 22),
        (held_item, center_x + 12, ground_y - 46, 18),
    ):
        if item is None or item_count(item) <= 0:
            continue
        icon = get_item_icon(item, icon_size)
        if icon is not None:
            pygame.draw.rect(screen, (38, 30, 25), (ix - 2, iy - 2, icon_size + 4, icon_size + 4))
            screen.blit(icon, (ix, iy))


def _interior_player_near(x, y, radius=2.0):
    if interior_state is None:
        return False
    return math.hypot(interior_state["player_x"] - x, interior_state["player_y"] - y) <= radius


def claim_structure_loot():
    """Stock the house chest once, then open it as a normal persistent chest."""
    if interior_state is None:
        return
    facade = _get_active_facade()
    if facade is None:
        return
    if not _interior_player_near(10.0, 5.0, 2.8):
        say("Move closer to the chest.", 1.5)
        return
    tx, ty = int(facade.get("door_x", 0)), int(facade.get("door_y", 0))
    slots = get_chest_slots(tx, ty)
    sid = interior_state.get("id", "")
    if sid not in structure_loot_claimed:
        free = [i for i, slot in enumerate(slots) if slot is None]
        for entry in interior_state.get("loot", []):
            if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                continue
            item, amount = entry
            try:
                amount = max(1, min(64, int(amount)))
            except (TypeError, ValueError, OverflowError):
                continue
            if (isinstance(item, int) and item in inventory or isinstance(item, str) and item in RESOURCE_ITEMS) and free:
                slots[free.pop(0)] = [item, amount]
        structure_loot_claimed.add(sid)
        interior_state["claimed"] = True
        say("You uncover the house's old supplies. The chest is yours now.", 2.5)
    open_chest(tx, ty)


def _pay_house_cost(costs):
    for item, amount in costs.items():
        if inventory.get(item, 0) < amount:
            return False
    for item, amount in costs.items():
        inventory[item] = max(0, inventory.get(item, 0) - amount)
    return True


def _sync_house_exterior(facade):
    """Update the one-tile door anchor; detailed facade art is composed at render time."""
    if not isinstance(facade, dict):
        return
    cx, dy = int(facade.get("door_x", -1)), int(facade.get("door_y", -1))
    if not (0 <= cx < WORLD_W and 0 <= dy < WORLD_H):
        return
    # The doorway remains a single tile. Block-built houses are restamped from
    # ordinary world blocks when expanded or remodelled, preserving their door anchor.
    if tree_layer[dy][cx] not in (DOOR_OPEN, DOOR_CLOSED):
        tree_layer[dy][cx] = DOOR_CLOSED
    if facade.get("block_house"):
        _stamp_house_blocks_into(world, tree_layer, background_layer, facade, surface_map, clear_old=True)
    _HOUSE_FACADE_CACHE.clear()


def repair_house():
    if interior_state is None:
        return
    if interior_state.get("repaired"):
        say("The house is already repaired.", 1.5)
        return
    if not _interior_player_near(7.5, 3.0, 2.2):
        say("Stand near the workbench to repair the house.", 1.8)
        return
    costs = {PLANKS: 8, GLASS: 2}
    if not _pay_house_cost(costs):
        say("Repairing needs 8 planks and 2 glass.", 2.0)
        return
    interior_state["repaired"] = True
    facade = _get_active_facade()
    if facade is not None:
        facade["repaired"] = True
        _sync_house_exterior(facade)
    play_sound("place")
    say("Repairs complete. The room feels like a home again.", 2.5)


def expand_house():
    if interior_state is None:
        return
    level = int(interior_state.get("level", 0))
    if level >= 2:
        say("This house has reached its expansion limit.", 2.0)
        return
    if not _interior_player_near(7.5, 3.0, 2.2):
        say("Use the workbench to plan an extension.", 1.8)
        return
    costs = {PLANKS: 12 if level == 0 else 20, WOOD: 4 if level == 0 else 8}
    if not _pay_house_cost(costs):
        say(f"Expansion needs {costs[PLANKS]} planks and {costs[WOOD]} wood.", 2.0)
        return
    interior_state["level"] = level + 1
    interior_state["room_w"] = 13 + (level + 1) * 2
    interior_state["room_h"] = 9 + level + 1
    facade = _get_active_facade()
    if facade is not None:
        facade["level"] = level + 1
        _sync_house_exterior(facade)
    play_sound("place")
    say("The house has grown. A new wing is ready to furnish.", 2.5)


def remodel_house():
    """Let the player choose a distinct timber, stone, or sandstone home finish."""
    if interior_state is None or not _interior_player_near(7.5, 3.0, 2.2):
        say("Stand near the workbench to remodel.", 1.8)
        return
    styles = [("wood", PLANKS, "timber"), ("stone", STONE_BRICK, "stone"), ("sand", SANDSTONE, "sandstone")]
    current = interior_state.get("style", "wood")
    idx = next((i for i, row in enumerate(styles) if row[0] == current), 0)
    target = styles[(idx + 1) % len(styles)]
    if not _pay_house_cost({target[1]: 8}):
        say(f"Remodelling needs 8 {target[2]} blocks.", 2.0)
        return
    interior_state["style"] = target[0]
    facade = _get_active_facade()
    if facade is not None:
        facade["style"] = target[0]
        facade["remodel"] = (int(facade.get("remodel", 0)) + 1) % 3
        _sync_house_exterior(facade)
    play_sound("place")
    say(f"House finish changed to {target[2]}.", 2.0)


def update_structure_interior(dt):
    global facing
    if interior_state is None or inventory_open:
        return
    keys = pygame.key.get_pressed()
    dx = (1 if keys[pygame.K_d] or keys[pygame.K_RIGHT] else 0) - (1 if keys[pygame.K_a] or keys[pygame.K_LEFT] else 0)
    dy = (1 if keys[pygame.K_s] or keys[pygame.K_DOWN] else 0) - (1 if keys[pygame.K_w] or keys[pygame.K_UP] else 0)
    if dx and dy:
        dx *= 0.7071
        dy *= 0.7071
    if dx:
        facing = 1 if dx > 0 else -1
    if dx or dy:
        interior_state["walk_phase"] = float(interior_state.get("walk_phase", 0.0)) + dt * 10.0
        interior_state["moving"] = True
    else:
        interior_state["moving"] = False
    speed = 4.3 * dt
    max_x = float(interior_state.get("room_w", 13) - 1.3)
    max_y = float(interior_state.get("room_h", 9) - 1.1)
    nx = max(0.8, min(max_x, interior_state["player_x"] + dx * speed))
    ny = max(0.8, min(max_y, interior_state["player_y"] + dy * speed))
    for obstacle in _interior_furniture_rects(interior_state):
        if obstacle.collidepoint(nx, interior_state["player_y"]):
            nx = interior_state["player_x"]
        if obstacle.collidepoint(interior_state["player_x"], ny):
            ny = interior_state["player_y"]
    interior_state["player_x"], interior_state["player_y"] = nx, ny


def draw_structure_interior():
    """Render a richly furnished block-built home interior using the game's own textures and avatar."""
    global _interior_chest_rect, _interior_exit_rect, _interior_close_rect
    if interior_state is None:
        return
    style = interior_state.get("style", "wood")
    palettes = {
        "wood": {"floor": PLANKS, "wall": WOOD_WALL, "trim": WOOD, "accent": (177, 125, 74), "rug": (130, 62, 54)},
        "sand": {"floor": SANDSTONE, "wall": STONE_WALL, "trim": SANDSTONE, "accent": (75, 137, 139), "rug": (164, 103, 59)},
        "stone": {"floor": STONE_BRICK, "wall": STONE_WALL, "trim": COBBLESTONE, "accent": (105, 148, 157), "rug": (92, 91, 112)},
    }
    pal = palettes.get(style, palettes["wood"])
    level = max(0, min(2, int(interior_state.get("level", 0))))
    room_w, room_h, tile = 13 + level * 2, 9 + level, 30
    interior_state["room_w"], interior_state["room_h"] = room_w, room_h
    room = pygame.Rect(SCREEN_W // 2 - room_w * tile // 2, 132, room_w * tile, room_h * tile)
    card = pygame.Rect(room.x - 35, 91, room.w + 70, room.h + 105)

    # The surrounding backdrop uses the same dark slate and warm wood language as the HUD.
    screen.fill((20, 29, 36))
    for yy in range(0, SCREEN_H, 32):
        shade = 3 if (yy // 32) % 2 else 0
        pygame.draw.line(screen, (23 + shade, 32 + shade, 39 + shade), (0, yy), (SCREEN_W, yy), 32)
    pygame.draw.rect(screen, (9, 12, 15), card.inflate(16, 16))
    pygame.draw.rect(screen, (45, 35, 29), card)
    pygame.draw.rect(screen, (133, 96, 60), card, 3)
    pygame.draw.rect(screen, (25, 31, 34), card.inflate(-10, -10), 2)

    title = BIG.render(interior_state.get("title", "Old House"), True, (238, 218, 178))
    screen.blit(title, (SCREEN_W // 2 - title.get_width() // 2, 14))
    state_label = "RESTORED HOME" if interior_state.get("repaired") else "A HOME TO RESTORE"
    subtitle = SMALL.render(f"{state_label}   •   EXPANSION {level}/2   •   {style.upper()} FINISH", True, (177, 190, 166))
    screen.blit(subtitle, (SCREEN_W // 2 - subtitle.get_width() // 2, 54))

    # Textured floor tiles are the exact same block art used in the outdoor world.
    floor_tex = pygame.transform.scale(block_texture(pal["floor"]), (tile, tile))
    wall_tex = pygame.transform.scale(block_texture(pal["wall"]), (tile, tile))
    trim_tex = pygame.transform.scale(block_texture(pal["trim"]), (tile, tile))
    pygame.draw.rect(screen, (7, 9, 11), room.inflate(20, 20))
    pygame.draw.rect(screen, (36, 29, 24), room.inflate(12, 12))
    # Outer wall courses and corner posts.
    for xx in range(room_w):
        screen.blit(wall_tex, (room.x + xx * tile, room.y - tile + 2))
        screen.blit(trim_tex, (room.x + xx * tile, room.bottom))
    for yy in range(room_h):
        screen.blit(trim_tex, (room.x - tile, room.y + yy * tile))
        screen.blit(trim_tex, (room.right, room.y + yy * tile))
    for ry in range(room_h):
        for rx in range(room_w):
            screen.blit(floor_tex, (room.x + rx * tile, room.y + ry * tile))
            if style == "wood":
                # Fine board seams and occasional knots, kept subtle like the block textures.
                yy = room.y + ry * tile + (tile // 2 if (ry + rx) % 2 else tile // 3)
                pygame.draw.line(screen, (104, 73, 48), (room.x + rx * tile + 3, yy),
                                 (room.x + (rx + 1) * tile - 3, yy), 1)
            elif (rx + ry * 2) % 3 == 0:
                pygame.draw.line(screen, (104, 103, 95), (room.x + rx * tile + 4, room.y + ry * tile + 7),
                                 (room.x + rx * tile + tile - 5, room.y + ry * tile + 7), 1)
    # Fine floor inlays and subtle wear make the room feel built, not like a flat menu.
    for ry in range(room_h):
        for rx in range(room_w):
            tx0, ty0 = room.x + rx * tile, room.y + ry * tile
            if (rx * 7 + ry * 11) % 13 == 0:
                pygame.draw.line(screen, (128, 91, 59) if style == "wood" else (121, 119, 108),
                                 (tx0 + 7, ty0 + tile - 7), (tx0 + 13, ty0 + tile - 7), 1)
            if (rx + ry * 3) % 17 == 0:
                pygame.draw.rect(screen, (177, 143, 103), (tx0 + tile - 5, ty0 + 5, 2, 2))
    pygame.draw.rect(screen, (25, 20, 17), room, 4)
    pygame.draw.rect(screen, (188, 146, 93), room, 1)

    # Window recesses, divided panes and warm interior light.
    for wx in (2, 6, room_w - 3):
        if wx >= room_w - 1:
            continue
        wr = pygame.Rect(room.x + wx * tile + 4, room.y - tile + 5, tile - 8, tile - 8)
        pygame.draw.rect(screen, (25, 34, 39), wr.inflate(4, 4))
        pygame.draw.rect(screen, (74, 129, 145), wr)
        pygame.draw.line(screen, (197, 212, 196), (wr.centerx, wr.y), (wr.centerx, wr.bottom), 2)
        pygame.draw.line(screen, (197, 212, 196), (wr.x, wr.centery), (wr.right, wr.centery), 2)
        pygame.draw.rect(screen, (179, 133, 83), wr.inflate(4, 4), 2)

    # Warm wall sconces cast restrained pools of light over the floor and furniture.
    glow_layer = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
    for gx, gy in ((room.x + tile * 4, room.y + 8), (room.right - tile * 4, room.y + 8),
                   (room.x + tile * 9, room.y + tile * 3)):
        pygame.draw.circle(glow_layer, (255, 174, 83, 25), (gx, gy + 28), 48)
        pygame.draw.circle(glow_layer, (255, 198, 112, 22), (gx, gy + 28), 29)
        pygame.draw.rect(screen, (78, 50, 30), (gx - 5, gy - 2, 10, 14))
        pygame.draw.rect(screen, (221, 164, 76), (gx - 3, gy, 6, 8))
        pygame.draw.rect(screen, (255, 225, 146), (gx - 1, gy + 1, 2, 4))
    screen.blit(glow_layer, (0, 0), special_flags=pygame.BLEND_RGBA_ADD)

    # Bed nook: thick timber frame, pillow, folded blanket and a side lamp.
    bed = pygame.Rect(room.x + tile + 4, room.y + tile + 4, tile * 2 - 8, tile * 2 - 8)
    pygame.draw.rect(screen, (35, 24, 18), bed.inflate(5, 5))
    pygame.draw.rect(screen, (105, 66, 39), bed)
    pygame.draw.rect(screen, (202, 190, 164), bed.inflate(-5, -5))
    pygame.draw.rect(screen, (91, 119, 143), (bed.x + 4, bed.y + 17, bed.w - 8, bed.h - 22))
    pygame.draw.rect(screen, (238, 225, 197), (bed.x + 5, bed.y + 5, bed.w - 10, 10))
    pygame.draw.line(screen, (61, 40, 27), (bed.x + 3, bed.bottom - 6), (bed.right - 3, bed.bottom - 6), 3)
    side = pygame.Rect(room.x + tile * 3 + 4, room.y + tile + 8, tile - 9, tile - 9)
    pygame.draw.rect(screen, (62, 41, 27), side.inflate(3, 3))
    pygame.draw.rect(screen, (151, 99, 55), side)
    pygame.draw.circle(screen, (255, 208, 115), side.center, 5)

    # Workbench and shelves: tool silhouettes, plans, books and storage jars.
    table = pygame.Rect(room.x + tile * 5 + 3, room.y + tile + 4, tile * 2 - 6, tile - 7)
    pygame.draw.rect(screen, (42, 28, 20), table.inflate(5, 5))
    pygame.draw.rect(screen, (106, 66, 38), table)
    pygame.draw.rect(screen, (177, 121, 69), table.inflate(-4, -4))
    pygame.draw.rect(screen, (225, 215, 187), (table.x + 4, table.y + 4, 15, 8))
    pygame.draw.line(screen, (74, 82, 83), (table.right - 15, table.y + 5), (table.right - 8, table.y + 12), 3)
    pygame.draw.line(screen, (82, 52, 32), (table.x + 8, table.bottom), (table.x + 8, table.bottom + 10), 3)
    pygame.draw.line(screen, (82, 52, 32), (table.right - 8, table.bottom), (table.right - 8, table.bottom + 10), 3)
    shelf = pygame.Rect(room.right - tile * 2 - 2, room.y + tile + 5, tile * 2 - 3, tile - 7)
    pygame.draw.rect(screen, (61, 39, 25), shelf.inflate(4, 4))
    pygame.draw.rect(screen, (130, 83, 46), shelf)
    for i, col in enumerate(((137, 61, 50), (62, 91, 118), (102, 128, 79), (199, 157, 92))):
        pygame.draw.rect(screen, col, (shelf.x + 4 + i * 8, shelf.y + 4, 5, shelf.h - 8))
    pygame.draw.line(screen, (195, 151, 91), (shelf.x + 2, shelf.bottom - 2), (shelf.right - 2, shelf.bottom - 2), 3)

    # Hearth and rug create a strong living-room focal point.
    hearth = pygame.Rect(room.x + tile * 9, room.y + tile * 4, tile + 1, tile + 2)
    pygame.draw.rect(screen, (38, 34, 32), hearth.inflate(5, 5))
    pygame.draw.rect(screen, (103, 103, 96), hearth)
    pygame.draw.rect(screen, (26, 28, 28), hearth.inflate(-7, -7))
    pygame.draw.polygon(screen, (219, 103, 47), ((hearth.centerx, hearth.y + 8), (hearth.x + 7, hearth.bottom - 6), (hearth.right - 7, hearth.bottom - 6)))
    pygame.draw.polygon(screen, (255, 204, 101), ((hearth.centerx, hearth.y + 14), (hearth.x + 12, hearth.bottom - 7), (hearth.right - 12, hearth.bottom - 7)))
    rug = pygame.Rect(room.x + tile * 5, room.y + tile * 5, tile * 3, tile * 2)
    pygame.draw.rect(screen, (45, 31, 29), rug)
    pygame.draw.rect(screen, pal["rug"], rug.inflate(-4, -4))
    pygame.draw.rect(screen, (214, 174, 115), rug.inflate(-10, -10), 2)
    pygame.draw.line(screen, (226, 188, 130), (rug.x + 10, rug.centery), (rug.right - 10, rug.centery), 2)

    # Storage cabinet and stools add visual density without blocking the walk path.
    cabinet = pygame.Rect(room.right - tile * 2 - 2, room.y + tile * 3, tile + 1, tile * 2 - 2)
    pygame.draw.rect(screen, (43, 28, 20), cabinet.inflate(4, 4))
    pygame.draw.rect(screen, (110, 70, 42), cabinet)
    pygame.draw.rect(screen, (166, 112, 65), cabinet.inflate(-5, -5), 2)
    pygame.draw.line(screen, (66, 43, 29), (cabinet.x + 3, cabinet.centery), (cabinet.right - 3, cabinet.centery), 2)
    pygame.draw.circle(screen, (229, 190, 108), (cabinet.centerx, cabinet.centery - 2), 2)
    stool = pygame.Rect(table.centerx - 7, table.bottom + 13, 14, 12)
    pygame.draw.rect(screen, (54, 35, 23), stool.inflate(3, 3))
    pygame.draw.rect(screen, (150, 99, 57), stool)

    # Expansion wings receive additional storage and a small plant/reading corner.
    if level >= 1:
        wing_x = room.x + 13 * tile
        pygame.draw.rect(screen, (78, 61, 43), (wing_x + 3, room.y + tile * 4, tile * 2 - 6, tile * 3), 2)
        pygame.draw.rect(screen, (117, 83, 51), (wing_x + 8, room.y + tile * 5, tile - 13, tile - 13))
        pygame.draw.rect(screen, (63, 113, 71), (wing_x + tile + 5, room.y + tile * 5, tile - 12, tile - 12))
        pygame.draw.circle(screen, (118, 175, 103), (wing_x + tile + 12, room.y + tile * 5 + 8), 6)
    if level >= 2:
        annex = pygame.Rect(room.x + tile * 13, room.y + tile * 8, tile * 2, tile)
        pygame.draw.rect(screen, (68, 48, 32), annex.inflate(2, 2))
        pygame.draw.rect(screen, (157, 113, 68), annex.inflate(-4, -4))
        pygame.draw.rect(screen, (214, 191, 146), (annex.x + 7, annex.y + 5, 13, 8))

    # Old damage is restrained and physical-looking; repair clears cracks and loose boards.
    if not interior_state.get("repaired"):
        for ox, oy in ((tile * 4, tile * 4), (tile * 8, tile * 7), (tile * 11, tile * 3)):
            pygame.draw.line(screen, (57, 43, 35), (room.x + ox, room.y + oy), (room.x + ox + 8, room.y + oy + 11), 2)
        for ox, oy in ((tile * 4, tile * 7), (tile * 8, tile * 3), (tile * 11, tile * 6)):
            pygame.draw.polygon(screen, (88, 72, 55), ((room.x + ox, room.y + oy), (room.x + ox + 8, room.y + oy - 2), (room.x + ox + 11, room.y + oy + 5)))
        label = SMALL.render("LOOSE BOARDS  •  CRACKED PLASTER  •  DUST", True, (197, 157, 113))
    else:
        label = SMALL.render("RESTORED  •  THIS HOME IS YOURS", True, (165, 203, 155))
    screen.blit(label, (room.centerx - label.get_width() // 2, room.bottom + 8))

    # The chest is the same persistent container used by outdoor chests.
    _interior_chest_rect = pygame.Rect(room.x + tile * 10 + 1, room.y + tile * 5 + 1, tile - 2, tile - 3)
    pygame.draw.rect(screen, (31, 21, 15), _interior_chest_rect.inflate(5, 5))
    pygame.draw.rect(screen, (113, 68, 36), _interior_chest_rect)
    pygame.draw.rect(screen, (193, 136, 71), _interior_chest_rect.inflate(-4, -4), 2)
    pygame.draw.line(screen, (52, 35, 24), (_interior_chest_rect.x + 2, _interior_chest_rect.centery), (_interior_chest_rect.right - 2, _interior_chest_rect.centery), 2)
    pygame.draw.rect(screen, (235, 197, 110), (_interior_chest_rect.centerx - 3, _interior_chest_rect.centery - 3, 6, 6))

    # Door mat and one-tile exit. The player must walk to the south threshold to leave.
    _interior_exit_rect = pygame.Rect(room.centerx - tile // 2, room.bottom - 5, tile, 22)
    pygame.draw.rect(screen, (42, 29, 21), _interior_exit_rect)
    pygame.draw.rect(screen, (163, 117, 72), _interior_exit_rect, 2)
    pygame.draw.line(screen, (214, 170, 110), (_interior_exit_rect.x + 4, _interior_exit_rect.y + 5), (_interior_exit_rect.right - 4, _interior_exit_rect.y + 5), 2)

    # A real top-down pixel avatar: hair/crown at the top, face and tunic visible,
    # separated legs and boots planted on the room floor. Armor follows the outdoor loadout.
    px = int(room.x + interior_state["player_x"] * tile + tile // 2)
    py = int(room.y + interior_state["player_y"] * tile + tile // 2)
    _draw_interior_avatar(
        px, py + 18, bool(interior_state.get("moving", False)),
        float(interior_state.get("walk_phase", player_anim_time * 10.0)),
    )

    _interior_close_rect = pygame.Rect(card.right - 34, card.y + 7, 26, 26)
    pygame.draw.rect(screen, (80, 47, 37), _interior_close_rect)
    pygame.draw.rect(screen, (218, 188, 143), _interior_close_rect, 2)
    xlbl = FONT.render("X", True, (247, 225, 190))
    screen.blit(xlbl, (_interior_close_rect.centerx - xlbl.get_width() // 2, _interior_close_rect.centery - xlbl.get_height() // 2))
    hints = SMALL.render("WASD MOVE   •   CLICK CHEST TO OPEN   •   R REPAIR   •   U EXPAND   •   H REMODEL   •   E EXIT", True, (225, 211, 183))
    screen.blit(hints, (SCREEN_W // 2 - hints.get_width() // 2, SCREEN_H - 27))

def draw_discovery_journal():
    """A compact in-world notebook UI using the same slate, wood and parchment palette."""
    global _journal_close_rect
    if not journal_open:
        return
    shade = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
    shade.fill((7, 11, 14, 190))
    screen.blit(shade, (0, 0))
    panel = pygame.Rect(92, 48, 776, 535)
    pygame.draw.rect(screen, (7, 10, 12), panel.inflate(14, 14))
    pygame.draw.rect(screen, (45, 35, 28), panel)
    pygame.draw.rect(screen, (133, 97, 60), panel.inflate(-7, -7), 3)
    pygame.draw.rect(screen, (24, 31, 34), panel.inflate(-15, -15), 2)
    # A single broad sheet, rather than a decorative open-book illustration.
    page = pygame.Rect(panel.x + 24, panel.y + 22, panel.w - 48, panel.h - 65)
    pygame.draw.rect(screen, (115, 81, 51), page.inflate(4, 4))
    pygame.draw.rect(screen, (216, 198, 158), page)
    pygame.draw.rect(screen, (239, 225, 194), page.inflate(-7, -7))
    # Paper grain, restrained edge wear and a stitched binding strip.
    for i in range(26):
        fx = page.x + 13 + (i * 47) % (page.w - 26)
        fy = page.y + 12 + (i * 71) % (page.h - 24)
        pygame.draw.rect(screen, (222, 207, 176), (fx, fy, 2, 2))
    pygame.draw.rect(screen, (103, 72, 48), (page.x + 8, page.y + 8, 9, page.h - 16))
    for yy in range(page.y + 15, page.bottom - 15, 18):
        pygame.draw.line(screen, (151, 110, 75), (page.x + 10, yy), (page.x + 15, yy + 4), 1)
    heading = BIG.render("FIELD NOTES", True, (75, 54, 38))
    screen.blit(heading, (page.x + 36, page.y + 20))
    sub = SMALL.render("YOUR MAP OF THOUGHTS  •  PLANS  •  NAMES  •  STORIES", True, (126, 92, 62))
    screen.blit(sub, (page.x + 39, page.y + 55))
    pygame.draw.line(screen, (165, 126, 87), (page.x + 36, page.y + 79), (page.right - 28, page.y + 79), 2)
    text_area = pygame.Rect(page.x + 38, page.y + 96, page.w - 69, page.h - 137)
    pygame.draw.rect(screen, (230, 217, 188), text_area)
    pygame.draw.rect(screen, (184, 156, 119), text_area, 1)
    pygame.draw.line(screen, (175, 105, 88), (text_area.x + 29, text_area.y + 4), (text_area.x + 29, text_area.bottom - 4), 2)
    for yy in range(text_area.y + 22, text_area.bottom, 23):
        pygame.draw.line(screen, (185, 166, 132), (text_area.x + 38, yy), (text_area.right - 8, yy), 1)
    font = pygame.font.Font(None, 22)
    line_h, max_w = 22, text_area.w - 58
    lines = []
    for paragraph in journal_text.split("\n"):
        line = ""
        for word in paragraph.split(" "):
            candidate = word if not line else line + " " + word
            if font.size(candidate)[0] <= max_w:
                line = candidate
            else:
                if line:
                    lines.append(line)
                while font.size(word)[0] > max_w:
                    cut = len(word)
                    while cut > 1 and font.size(word[:cut])[0] > max_w:
                        cut -= 1
                    lines.append(word[:cut]); word = word[cut:]
                line = word
        lines.append(line)
    visible_count = max(1, (text_area.h - 12) // line_h)
    end_line = max(0, len(lines) - journal_scroll)
    visible = lines[max(0, end_line - visible_count):end_line]
    yy = text_area.y + 7
    for line in visible:
        if yy + line_h > text_area.bottom:
            break
        if line:
            screen.blit(font.render(line, True, (67, 50, 36)), (text_area.x + 43, yy))
        yy += line_h
    if int(pygame.time.get_ticks() / 500) % 2 == 0 and journal_scroll == 0 and yy + 16 < text_area.bottom:
        pygame.draw.line(screen, (70, 50, 36), (text_area.x + 43, yy), (text_area.x + 43, yy + 15), 2)
    counter = SMALL.render(f"{len(journal_text)} / 12000 CHARACTERS", True, (117, 84, 56))
    screen.blit(counter, (page.x + 38, page.bottom - 25))
    hint = SMALL.render("TYPE TO WRITE   •   BACKSPACE TO EDIT   •   PAGE UP/DOWN TO SCROLL", True, (218, 199, 165))
    screen.blit(hint, (panel.centerx - hint.get_width() // 2, panel.bottom + 7))
    _journal_close_rect = pygame.Rect(panel.right - 39, panel.y - 4, 30, 30)
    pygame.draw.rect(screen, (75, 43, 34), _journal_close_rect)
    pygame.draw.rect(screen, (222, 194, 151), _journal_close_rect, 2)
    xs = FONT.render("X", True, (249, 229, 194))
    screen.blit(xs, (_journal_close_rect.centerx - xs.get_width() // 2, _journal_close_rect.centery - xs.get_height() // 2))

def draw_hud():
    slot_rects, inv_btn_rect, start_x, y, total_w, slot_w = get_hud_hotbar_rects()

    bar_y = y - 24
    # Soft dark glass backing gives the survival meters a clean, cohesive HUD.
    meter_back = pygame.Rect(start_x - 7, y - 31, total_w + 14, 26)
    pygame.draw.rect(screen, (17, 25, 31), meter_back, border_radius=7)
    pygame.draw.rect(screen, (91, 111, 117), meter_back, 1, border_radius=7)
    pygame.draw.line(screen, (145, 164, 163), (meter_back.x + 5, meter_back.y + 2), (meter_back.right - 5, meter_back.y + 2), 1)
    # Ten hearts and ten drumsticks in paired, evenly spaced groups.
    heart_x = start_x + 4
    hunger_x = start_x + total_w - 184
    for i in range(10):
        heart_value = max(0.0, min(10.0, health / 10.0 - i))
        heart_state = "full" if heart_value >= 0.95 else ("half" if heart_value >= 0.45 else "empty")
        _draw_hud_heart(screen, heart_x + i * 18, bar_y, heart_state)
        food_value = max(0.0, min(10.0, hunger / 10.0 - i))
        food_state = "full" if food_value >= 0.95 else ("half" if food_value >= 0.45 else "empty")
        _draw_hud_hunger(screen, hunger_x + i * 18, bar_y - 1, food_state)

    xp_y = y - 7
    pygame.draw.rect(screen, (24, 28, 24), (start_x, xp_y, total_w, 4))
    pygame.draw.rect(screen, (110, 225, 75), (start_x, xp_y, int(total_w * max(0.0, min(1.0, xp_progress))), 4))

    if held_popup_timer > 0.0 and held_popup_text:
        alpha = min(255, int(255 * min(1.0, held_popup_timer / 0.45)))
        pop_surf = SMALL.render(held_popup_text, True, (255, 255, 255))
        pop_w, pop_h = pop_surf.get_width() + 14, pop_surf.get_height() + 6
        pop_box = pygame.Surface((pop_w, pop_h), pygame.SRCALPHA)
        pop_box.fill((20, 22, 28, int(alpha * 0.78)))
        pop_box.blit(pop_surf, (7, 3))
        screen.blit(pop_box, (SCREEN_W // 2 - pop_w // 2, bar_y - pop_h - 6))

    for i, rect in enumerate(slot_rects):
        pygame.draw.rect(screen, (55, 55, 62) if i == selected_slot else (35, 35, 42), rect)
        pygame.draw.rect(screen, (250, 240, 140) if i == selected_slot else (110, 110, 125), rect, 2 if i == selected_slot else 1)
        item = HOTBAR[i]
        if item is not None:
            cnt = item_count(item)
            if cnt > 0:
                draw_item_icon(screen, item, rect.inflate(-10, -10))
                if is_tool_item(item):
                    ratio = get_tool_durability_ratio(item)
                    if ratio < 0.999:
                        bw = slot_w - 10
                        pygame.draw.rect(screen, (24, 24, 24), (rect.x + 5, rect.bottom - 7, bw, 3))
                        col = (80, 220, 90) if ratio > 0.5 else ((235, 195, 50) if ratio > 0.22 else (225, 60, 60))
                        pygame.draw.rect(screen, col, (rect.x + 5, rect.bottom - 7, max(1, int(bw * ratio)), 3))
                if creative_mode:
                    cnt_surf = SMALL.render("∞", True, (255, 255, 255))
                    screen.blit(cnt_surf, (rect.right - cnt_surf.get_width() - 4, rect.bottom - cnt_surf.get_height() - 2))
                elif cnt > 1:
                    cnt_surf = SMALL.render(str(cnt), True, (255, 255, 255))
                    screen.blit(cnt_surf, (rect.right - cnt_surf.get_width() - 4, rect.bottom - cnt_surf.get_height() - 2))
        num_surf = SMALL.render(str(i + 1), True, (210, 210, 220))
        screen.blit(num_surf, (rect.x + 4, rect.y + 2))
    _draw_hud_inventory_button(inv_btn_rect)

    off_item = get_offhand_item()
    off_rect = pygame.Rect(start_x - slot_w - 14, y, slot_w, slot_w)
    pygame.draw.rect(screen, (42, 38, 34), off_rect)
    pygame.draw.rect(screen, (245, 195, 90) if off_item in LIGHT_ITEMS else (105, 105, 120), off_rect, 2 if off_item in LIGHT_ITEMS else 1)
    if off_item is not None:
        draw_item_icon(screen, off_item, off_rect.inflate(-10, -10))
    off_lbl = SMALL.render("X", True, (235, 220, 175))
    screen.blit(off_lbl, (off_rect.x + 4, off_rect.y + 2))

    p_tx = max(0, min(WORLD_W - 1, int(player.centerx // TILE)))
    biome_name = (biome_map[p_tx] if p_tx < len(biome_map) else "plains").title()
    phase = "Day" if is_daytime_now() else "Night"
    w_tag = f" | {weather_state.title()}" if weather_state != "clear" else ""
    status = SMALL.render(
        f"X:{int(player.centerx // TILE)} Y:{int(player.centery // TILE)} | {biome_name} | {phase}{w_tag} | {'CREATIVE' if creative_mode else 'SURVIVAL'} | E: Inv | J: Journal | T: Torch | F1/X: Close | F3: Mode | F4: Catalogue | F5: Save | F6: Export | M: Map",
        True, (255, 255, 255),
    )
    status_bg = pygame.Surface((status.get_width() + 12, status.get_height() + 6), pygame.SRCALPHA)
    status_bg.fill((20, 22, 28, 165))
    screen.blit(status_bg, (10, 10))
    screen.blit(status, (16, 13))

    if message and message_timer > 0:
        msg_surf = FONT.render(message, True, (255, 248, 190))
        msg_bg = pygame.Surface((msg_surf.get_width() + 16, msg_surf.get_height() + 8), pygame.SRCALPHA)
        msg_bg.fill((20, 22, 28, 175))
        mx_pos = SCREEN_W // 2 - msg_bg.get_width() // 2
        screen.blit(msg_bg, (mx_pos, 42))
        screen.blit(msg_surf, (mx_pos + 8, 46))

    if damage_flash_timer > 0.0 and not game_over:
        alpha = int(105 * min(1.0, damage_flash_timer / 0.42))
        hit_overlay = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        hit_overlay.fill((220, 24, 28, alpha))
        screen.blit(hit_overlay, (0, 0))
    if game_over:
        shade = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
        shade.fill((12, 8, 12, 205))
        screen.blit(shade, (0, 0))
        # Subtle dark-red vignette and pixel-framed Minecraft-style death panel.
        panel = pygame.Rect(SCREEN_W//2-230, SCREEN_H//2-138, 460, 276)
        pygame.draw.rect(screen, (12, 12, 16), panel.inflate(8, 8))
        pygame.draw.rect(screen, (54, 45, 47), panel)
        pygame.draw.rect(screen, (105, 77, 77), panel, 3)
        pygame.draw.line(screen, (154, 112, 105), (panel.x+4, panel.y+4), (panel.right-5, panel.y+4), 2)
        title = BIG.render("You Died!", True, (190, 48, 48))
        title_shadow = BIG.render("You Died!", True, (35, 12, 14))
        tx = panel.centerx-title.get_width()//2
        screen.blit(title_shadow, (tx+3, panel.y+28+3))
        screen.blit(title, (tx, panel.y+28))
        subtitle = SMALL.render("Your adventure is not over.", True, (210, 205, 195))
        screen.blit(subtitle, (panel.centerx-subtitle.get_width()//2, panel.y+83))
        global _death_respawn_rect, _death_save_rect
        _death_respawn_rect = pygame.Rect(panel.x+58, panel.y+126, panel.width-116, 42)
        _death_save_rect = pygame.Rect(panel.x+58, panel.y+178, panel.width-116, 42)
        mx, my = pygame.mouse.get_pos()
        for rr, label, base in ((_death_respawn_rect, "Respawn", (93, 145, 70)), (_death_save_rect, "Save World", (91, 91, 99))):
            hover = rr.collidepoint(mx, my)
            col = tuple(min(255, c+18) for c in base) if hover else base
            pygame.draw.rect(screen, (18, 18, 20), rr.inflate(4, 4))
            pygame.draw.rect(screen, (49, 48, 48), rr)
            pygame.draw.rect(screen, col, rr.inflate(-4, -4))
            pygame.draw.line(screen, (205, 205, 195), (rr.x+3, rr.y+3), (rr.right-4, rr.y+3), 2)
            pygame.draw.line(screen, (38, 38, 38), (rr.x+3, rr.bottom-3), (rr.right-4, rr.bottom-3), 2)
            txt = FONT.render(label, True, (255, 255, 255))
            screen.blit(txt, (rr.centerx-txt.get_width()//2, rr.centery-txt.get_height()//2))
        if settings.get("hardcore", False):
            note = SMALL.render("Hardcore world: respawning is disabled", True, (236, 174, 174))
            screen.blit(note, (panel.centerx-note.get_width()//2, panel.bottom-24))


# ---------------------------------------------------------------------------
# Main Loop
# ---------------------------------------------------------------------------


# Restored core systems and initialization omitted from the V61 package.
def _build_recipes() -> list[tuple[int, int, list, object, int]]:
    recipes: list[tuple[int, int, list, object, int]] = [
        (1, 1, [[WOOD]], PLANKS, 4),
        (1, 1, [[BIRCH_WOOD]], BIRCH_PLANKS, 4),
        (1, 1, [[SPRUCE_WOOD]], SPRUCE_PLANKS, 4),
        (1, 2, [["wheat"], ["wheat"]], "bread", 1),
        (3, 1, [["wheat", "wheat", "wheat"]], "bread", 1),
        (1, 3, [["wheat"], ["wheat"], ["wheat"]], "bread", 1),
        (3, 3, [[None, "stick", "wheat"], ["stick", None, "wheat"], [None, "stick", "wheat"]], "bow", 1),
        (3, 3, [["wheat", "stick", None], ["wheat", None, "stick"], ["wheat", "stick", None]], "bow", 1),
        (1, 3, [["coal"], ["stick"], ["wheat"]], "arrow", 4),
        (1, 3, [["coal"], ["stick"], ["wool"]], "arrow", 4),
        (3, 3, [["stick", None, "stick"], ["stick", "stick", "stick"], ["stick", None, "stick"]], LADDER, 3),
    ]
    # Full 4-material x 4-slot armour recipes (Leather, Gold, Iron, Diamond).
    armor_sets = [
        ("leather", "leather_cap", "leather_tunic", "leather_leggings", "leather_boots"),
        ("gold_ingot", "gold_helmet", "gold_chestplate", "gold_leggings", "gold_boots"),
        ("iron_ingot", "iron_helmet", "iron_chestplate", "iron_leggings", "iron_boots"),
        ("diamond", "diamond_helmet", "diamond_chestplate", "diamond_leggings", "diamond_boots"),
    ]
    for mat, head_id, chest_id, legs_id, feet_id in armor_sets:
        recipes.extend([
            (3, 2, [[mat, mat, mat], [mat, None, mat]], head_id, 1),
            (3, 3, [[mat, None, mat], [mat, mat, mat], [mat, mat, mat]], chest_id, 1),
            (3, 3, [[mat, mat, mat], [mat, None, mat], [mat, None, mat]], legs_id, 1),
            (3, 2, [[mat, None, mat], [mat, None, mat]], feet_id, 1),
        ])
    for p_b in PLANK_BLOCKS:
        recipes.append((3, 2, [["wool", "wool", "wool"], [p_b, p_b, p_b]], BED, 1))
        recipes.extend([
            (1, 2, [[p_b], [p_b]], "stick", 4),
            (2, 1, [[p_b, p_b]], WOOD_WALL, 4),
            (2, 2, [[p_b, p_b], [p_b, p_b]], CRAFTING_TABLE, 1),
            (2, 2, [[p_b, p_b], [None, "stick"]], "wooden_hoe", 1),
            (2, 2, [[p_b, p_b], ["stick", None]], "wooden_hoe", 1),
            (2, 3, [[p_b, p_b], [None, "stick"], [None, "stick"]], "wooden_hoe", 1),
            (2, 3, [[p_b, p_b], ["stick", None], ["stick", None]], "wooden_hoe", 1),
            (3, 3, [[p_b, p_b, p_b], [None, "stick", None], [None, "stick", None]], "wooden_pickaxe", 1),
            (2, 3, [[p_b, p_b], [p_b, "stick"], [None, "stick"]], "wooden_axe", 1),
            (2, 3, [[p_b, p_b], ["stick", p_b], ["stick", None]], "wooden_axe", 1),
            (1, 3, [[p_b], ["stick"], ["stick"]], "wooden_shovel", 1),
            (1, 3, [[p_b], [p_b], ["stick"]], "wooden_sword", 1),
            (3, 3, [[p_b, p_b, p_b], [p_b, None, p_b], [p_b, p_b, p_b]], CHEST, 1),
            (2, 3, [[p_b, p_b], [p_b, p_b], [p_b, p_b]], DOOR_CLOSED, 1),
            (3, 2, [[p_b, "stick", p_b], [p_b, "stick", p_b]], FENCE, 3),
        ])
    tool_tiers = [
        (COBBLESTONE, "stone_pickaxe", "stone_axe", "stone_shovel", "stone_sword"),
        ("iron_ingot", "iron_pickaxe", "iron_axe", "iron_shovel", "iron_sword"),
        ("gold_ingot", "golden_pickaxe", "golden_axe", "golden_shovel", "golden_sword"),
        ("diamond", "diamond_pickaxe", "diamond_axe", "diamond_shovel", "diamond_sword"),
    ]
    for s_b, pick_id, axe_id, shovel_id, sword_id in tool_tiers:
        recipes.extend([
            (3, 3, [[s_b, s_b, s_b], [None, "stick", None], [None, "stick", None]], pick_id, 1),
            (2, 3, [[s_b, s_b], [s_b, "stick"], [None, "stick"]], axe_id, 1),
            (2, 3, [[s_b, s_b], ["stick", s_b], ["stick", None]], axe_id, 1),
            (1, 3, [[s_b], ["stick"], ["stick"]], shovel_id, 1),
            (1, 3, [[s_b], [s_b], ["stick"]], sword_id, 1),
        ])
    recipes.extend([
        (3, 2, [["iron_ingot", None, "iron_ingot"], [None, "iron_ingot", None]], "empty_bucket", 1),
        (1, 2, [["coal"], ["stick"]], TORCH, 4),
        (1, 2, [[COAL], ["stick"]], TORCH, 4),
        (1, 2, [["iron_ingot"], [TORCH]], LANTERN, 1),
        (2, 1, [[COBBLESTONE, COBBLESTONE]], STONE_WALL, 4),
        (2, 1, [[STONE, STONE]], STONE_WALL, 4),
        (2, 2, [[STONE, STONE], [STONE, STONE]], STONE_BRICK, 4),
        (2, 2, [[SAND, SAND], [SAND, SAND]], SANDSTONE, 4),
        (3, 3, [[COBBLESTONE, COBBLESTONE, COBBLESTONE], [COBBLESTONE, None, COBBLESTONE], [COBBLESTONE, COBBLESTONE, COBBLESTONE]], FURNACE, 1),
    ])
    return recipes

def say(text, seconds=2.5):
    global message, message_timer
    message = text
    message_timer = seconds

def item_label(item):
    if item is None:
        return ""
    return BLOCKS[item]["name"] if isinstance(item, int) else str(item).replace("_", " ").title()

def item_count(item) -> int:
    if item is None:
        return 0
    if globals().get("creative_mode", False):
        return 999
    if isinstance(item, int):
        return inventory.get(item, 0)
    return resources.get(item, 0)

def is_tool_item(item) -> bool:
    return isinstance(item, str) and item in TOOL_MAX_DURABILITY

def ensure_tool_durability(item_name: str, force_full: bool = False) -> int:
    max_d = TOOL_MAX_DURABILITY.get(item_name, 0)
    if max_d <= 0:
        return 0
    if force_full or item_name not in tool_durability or tool_durability[item_name] <= 0:
        tool_durability[item_name] = max_d
    return min(tool_durability[item_name], max_d)

def get_tool_durability_ratio(item_name: str) -> float:
    max_d = TOOL_MAX_DURABILITY.get(item_name, 0)
    if max_d <= 0 or resources.get(item_name, 0) <= 0:
        return 1.0
    return max(0.0, min(1.0, ensure_tool_durability(item_name) / max_d))

def _remove_depleted_tool(item_name: str):
    global drag_stack, offhand_slot
    tool_durability.pop(item_name, None)
    resources[item_name] = max(0, resources.get(item_name, 0) - 1)
    if resources[item_name] <= 0:
        for i, h_item in enumerate(HOTBAR):
            if h_item == item_name:
                HOTBAR[i] = None
        for lst in (inv_slots, hotbar_stacks, equipped_slots):
            for idx, sl in enumerate(lst):
                if sl is not None and sl[0] == item_name:
                    lst[idx] = None
        if drag_stack is not None and drag_stack[0] == item_name:
            drag_stack = None
        if offhand_slot is not None and offhand_slot[0] == item_name:
            offhand_slot = None
        for a_key, asl in armor_slots.items():
            if asl is not None and asl[0] == item_name:
                armor_slots[a_key] = None

def damage_tool(item_name: str, amount: int = 1) -> bool:
    if globals().get("creative_mode", False):
        return False
    if not is_tool_item(item_name):
        return False
    if resources.get(item_name, 0) <= 0:
        return False
    cur = ensure_tool_durability(item_name) - max(1, amount)
    if cur <= 0:
        _remove_depleted_tool(item_name)
        play_sound("break_wood")
        say(f"Your {item_label(item_name)} broke!")
        return True
    tool_durability[item_name] = cur
    if cur <= max(2, TOOL_MAX_DURABILITY[item_name] // 8):
        say(f"{item_label(item_name)} is low durability ({cur})!", 1.8)
    return False

def get_offhand_item():
    if offhand_slot is not None and offhand_slot[1] > 0:
        if item_count(offhand_slot[0]) > 0:
            return offhand_slot[0]
    return None

def toggle_offhand_torch():
    global offhand_slot
    cur = get_offhand_item()
    if cur in LIGHT_ITEMS:
        offhand_slot = None
        say(f"Put {item_label(cur)} away from offhand.", 1.6)
        return
    held = HOTBAR[selected_slot]
    if held in LIGHT_ITEMS and item_count(held) > 0:
        offhand_slot = [held, 1]
        say(f"Equipped {item_label(held)} in offhand! Hold Left-Click to mine with light.", 2.2)
        return
    for light_b in (TORCH, LANTERN):
        if inventory.get(light_b, 0) > 0:
            offhand_slot = [light_b, 1]
            say(f"Equipped {BLOCKS[light_b]['name']} in offhand! Hold Left-Click to mine with light.", 2.2)
            return
    say("No Torch or Lantern in inventory to equip in offhand.", 1.8)

def get_active_light_sources() -> list[tuple[float, float, int, tuple[int, int, int]]]:
    sources: list[tuple[float, float, int, tuple[int, int, int]]] = []
    crystal_sources = []
    min_x = max(0, int(camera_x // TILE) - 6)
    max_x = min(WORLD_W - 1, int((camera_x + SCREEN_W) // TILE) + 6)
    min_y = max(0, int(camera_y // TILE) - 6)
    max_y = min(WORLD_H - 1, int((camera_y + SCREEN_H) // TILE) + 6)

    for ty in range(min_y, max_y + 1):
        for tx in range(min_x, max_x + 1):
            scenery_b = tree_canopy_layer[ty][tx] if tree_canopy_layer[ty][tx] != AIR else tree_layer[ty][tx]
            b = world[ty][tx] if world[ty][tx] in LIGHT_ITEMS else (scenery_b if scenery_b in LIGHT_ITEMS else AIR)
            if b == TORCH:
                sources.append((tx * TILE + TILE * 0.5, ty * TILE + TILE * 0.5, TILE * 2.8, (255, 174, 91)))
            elif b == LANTERN:
                sources.append((tx * TILE + TILE * 0.5, ty * TILE + TILE * 0.5, TILE * 3.5, (255, 196, 119)))
            elif scenery_b == GLOW_CRYSTAL:
                # Crystal clusters softly illuminate nearby tunnels. Keep only
                # the closest 18 active to bound lighting cost in dense caves.
                lx, ly = tx * TILE + TILE * 0.5, ty * TILE + TILE * 0.5
                dist2 = (lx - player.centerx) ** 2 + (ly - player.centery) ** 2
                crystal_sources.append((dist2, (lx, ly, int(TILE * 3.15), (104, 224, 239))))
            elif tree_layer[ty][tx] == FURNACE:
                f_ent = furnace_inventories.get(f"{tx},{ty}")
                if f_ent and f_ent.get("burn_left", 0.0) > 0.0:
                    sources.append((tx * TILE + TILE * 0.5, ty * TILE + TILE * 0.5, TILE * 2.6, (255, 146, 56)))

    if crystal_sources:
        sources.extend(item[1] for item in sorted(crystal_sources, key=lambda item: item[0])[:14])

    held = HOTBAR[selected_slot] if 0 <= selected_slot < len(HOTBAR) else None
    off_item = get_offhand_item()
    is_mining = mining_target is not None and pygame.mouse.get_pressed()[0]

    carried_light = None
    if off_item in LIGHT_ITEMS:
        carried_light = off_item
    elif held in LIGHT_ITEMS and item_count(held) > 0:
        carried_light = held

    if carried_light is not None:
        boost = 1.22 if is_mining else 1.0
        if carried_light == LANTERN:
            rad = int(TILE * 3.5 * boost)
            col = (255, 210, 125)
        else:
            rad = int(TILE * 2.8 * boost)
            col = (255, 188, 92)
        sources.append((float(player.centerx + facing * 10), float(player.centery - 8), rad, col))

    return sources

def _get_light_mask(radius: int, darkness_alpha: int) -> pygame.Surface:
    """Cached radial subtractive mask; avoids rebuilding dozens of circles each frame."""
    radius = max(1, int(radius))
    darkness_alpha = max(0, min(255, int(darkness_alpha)))
    key = (radius, darkness_alpha)
    cached = _light_mask_cache.get(key)
    if cached is not None:
        return cached
    mask = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
    for step in range(64, 0, -1):
        frac = step / 64.0
        circle_radius = max(2, int(radius * frac))
        strength = int(darkness_alpha * (1.0 - frac) ** 1.75)
        if strength:
            pygame.draw.circle(mask, (0, 0, 0, strength), (radius, radius), circle_radius)
    if len(_light_mask_cache) >= 48:
        _light_mask_cache.clear()
    _light_mask_cache[key] = mask
    return mask

def _get_glow_sprite(radius: int, rgb: tuple[int, int, int]) -> pygame.Surface:
    key = (radius, rgb[0], rgb[1], rgb[2])
    cached = _light_glow_cache.get(key)
    if cached is not None:
        return cached
    size = max(16, radius * 2)
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    r_f = float(radius)
    steps = 64
    for i in range(steps, 0, -1):
        frac = i / steps
        cur_r = max(1, int(r_f * frac))
        # Low-opacity warm tint fades continuously toward the edge instead of
        # producing a bright, sharply defined circular lamp.
        alpha = int(22 * ((1.0 - frac) ** 2.0))
        if alpha > 0:
            pygame.draw.circle(surf, (rgb[0], rgb[1], rgb[2], alpha), (radius, radius), cur_r)
    _light_glow_cache[key] = surf
    return surf

def biome_at_x(x: int) -> str:
    # One continuous ocean biome occupies the far western edge of new worlds.
    if x < 18:
        return "ocean"
    if x < 60:
        return "plains"
    if x < 104:
        return "forest"
    if x < 150:
        return "desert"
    return "snow"

def make_world():
    global tree_canopy_layer, background_layer, generated_structure_chests, generated_facades
    grid = [[AIR for _ in range(WORLD_W)] for _ in range(WORLD_H)]
    background_layer = [[AIR for _ in range(WORLD_W)] for _ in range(WORLD_H)]
    tree_canopy_layer = [[AIR for _ in range(WORLD_W)] for _ in range(WORLD_H)]
    generated_structure_chests = []
    generated_facades = []
    t_layer = [[AIR for _ in range(WORLD_W)] for _ in range(WORLD_H)]
    b_map = ["plains" for _ in range(WORLD_W)]
    surface = []

    for x in range(WORLD_W):
        biome = biome_at_x(x)
        b_map[x] = biome
        if biome == "plains":
            y = 26 - round(1.5 * math.sin(x / 6))
            top_b, sub_b = GRASS, DIRT
        elif biome == "forest":
            y = 25 - round(2.2 * math.sin((x - 42) / 6.5))
            top_b, sub_b = GRASS, DIRT
        elif biome == "desert":
            y = 27 - round(1.8 * math.sin((x - 86) / 7.5))
            top_b, sub_b = SAND, SANDSTONE
        elif biome == "snow":
            y = 25 - round(2.0 * math.sin((x - 132) / 6.0))
            top_b, sub_b = SNOW_BLOCK, DIRT
        else:  # ocean floor: a gently descending sandy shelf
            y = 28 + (17 - x) // 4
            top_b, sub_b = SAND, SANDSTONE

        # Keep biome boundaries walkable and visually connected. Biome materials
        # still change at their borders, but the terrain profile eases between them.
        if surface:
            y = max(surface[-1] - 1, min(surface[-1] + 1, y))
        surface.append(y)
        for yy in range(y, WORLD_H):
            depth = yy - y
            if depth == 0:
                grid[yy][x] = top_b
            elif depth < 5:
                grid[yy][x] = sub_b
            else:
                grid[yy][x] = STONE

    # Fill one connected ocean at the western world edge. The waterline is flat,
    # while the sandy seabed slopes down toward the outer boundary.
    sea_level = 26
    ocean_start = 0
    for ox in range(ocean_start, 18):
        for oy in range(sea_level, surface[ox]):
            if grid[oy][ox] == AIR:
                grid[oy][ox] = WATER

    # Ocean life: kelp groves, coral patches and small fish silhouettes.
    ocean_rng = random.Random(69069)
    for ox in range(ocean_start + 1, 17):
        seabed_y = surface[ox]
        if seabed_y <= sea_level + 1:
            continue
        roll = ocean_rng.random()
        if roll < 0.34 and seabed_y - 1 > sea_level:
            t_layer[seabed_y - 1][ox] = KELP
            if ocean_rng.random() < 0.42 and seabed_y - 2 > sea_level:
                t_layer[seabed_y - 2][ox] = KELP
        elif roll < 0.49 and seabed_y - 1 > sea_level:
            t_layer[seabed_y - 1][ox] = CORAL

    # Surface ponds: waterline is level with the surrounding ground, with a
    # shallow one-block basin and raised natural banks at either end.
    for pond_left, pond_right in ((23, 29), (73, 78)):
        pond_floor = DIRT
        for px in range(pond_left, pond_right + 1):
            sy = surface[px]
            if grid[sy][px] in (GRASS, SAND):
                pond_floor = SANDSTONE if b_map[px] == "desert" else DIRT
                # Keep the basin bottom solid; the water tile replaces the topsoil
                # tile so its surface meets the adjacent terrain at the same height.
                grid[sy][px] = WATER
                if sy + 1 < WORLD_H:
                    grid[sy + 1][px] = pond_floor
                if sy + 2 < WORLD_H and grid[sy + 2][px] == WATER:
                    grid[sy + 2][px] = pond_floor
        # Blend the shore into the terrain rather than leaving a vertical cut.
        for bank_x, rise in ((pond_left - 1, 0), (pond_right + 1, 0)):
            if 0 <= bank_x < WORLD_W:
                by = surface[bank_x]
                grid[by][bank_x] = GRASS if b_map[bank_x] != "desert" else SAND

    # Small biome landmarks: a desert oasis and a walkable frozen lake.
    # Both use existing blocks and shallow, supported terrain so they do not
    # introduce a new fluid or collision system.
    oasis_x = 114
    oasis_y = surface[oasis_x]
    if b_map[oasis_x] == "desert":
        for ox in range(oasis_x - 2, oasis_x + 3):
            if grid[oasis_y][ox] == SAND:
                grid[oasis_y][ox] = WATER if abs(ox - oasis_x) <= 1 else SAND
                if oasis_y + 1 < WORLD_H:
                    grid[oasis_y + 1][ox] = SANDSTONE
        # A small date-palm silhouette and a lantern-marked supply cache.
        for oy in range(oasis_y - 4, oasis_y):
            t_layer[oy][oasis_x + 3] = WOOD
        for ox in range(oasis_x + 1, oasis_x + 6):
            for oy in range(oasis_y - 5, oasis_y - 2):
                if 0 <= ox < WORLD_W and 0 <= oy < WORLD_H and abs(ox - (oasis_x + 3)) + abs(oy - (oasis_y - 4)) <= 3:
                    tree_canopy_layer[oy][ox] = LEAVES

    frozen_x = 154
    frozen_y = surface[frozen_x]
    if b_map[frozen_x] == "snow":
        # Glass is already solid and has the game's existing ice-like texture.
        for fx in range(frozen_x - 2, frozen_x + 3):
            lake_y = surface[fx]
            if grid[lake_y][fx] == SNOW_BLOCK:
                grid[lake_y][fx] = GLASS
                if lake_y + 1 < WORLD_H:
                    grid[lake_y + 1][fx] = SNOW_BLOCK
        for fx in (frozen_x - 3, frozen_x + 3):
            if 0 <= fx < WORLD_W and grid[frozen_y][fx] == SNOW_BLOCK:
                t_layer[frozen_y - 1][fx] = SPRUCE_LEAVES

    # Sugar cane grows in small clumps on shore soil beside naturally generated water.
    cane_rng = random.Random(73073)
    for px in range(1, WORLD_W - 1):
        sy = surface[px]
        if grid[sy][px] not in (GRASS, DIRT, SAND):
            continue
        shore_water = any(grid[sy][nx] == WATER for nx in (px - 1, px + 1) if 0 <= nx < WORLD_W)
        # Include pond edges and the ocean's shallow western shoreline.
        shore_water = shore_water or any(grid[sy - 1][nx] == WATER for nx in (px - 1, px + 1) if 0 <= nx < WORLD_W and sy > 0)
        if shore_water and cane_rng.random() < 0.72 and sy > 1 and grid[sy - 1][px] == AIR:
            height = cane_rng.randint(1, 3)
            for h in range(height):
                if sy - 1 - h >= 0 and grid[sy - 1 - h][px] == AIR:
                    grid[sy - 1 - h][px] = SUGAR_CANE

    # Procedural cave overhaul: broad chambers joined by winding, variable-width
    # tunnels, occasional vertical drops, and smaller side pockets.  The seeded
    # layout is deterministic so newly generated worlds remain reproducible.
    cave_rng = random.Random(63021)
    cave_rooms = []
    room_centres = [
        (18, 40, 8.5, 4.2), (48, 44, 16.0, 7.0), (70, 40, 9.5, 4.6),
        (96, 47, 14.0, 7.0), (123, 42, 9.5, 4.5), (151, 48, 11.5, 5.2),
        (34, 56, 8.5, 4.0), (83, 56, 10.0, 4.2), (137, 57, 9.5, 4.0),
    ]

    def carve_ellipse(cx, cy, rx, ry):
        left=max(2,int(cx-rx-1)); right=min(WORLD_W-2,int(cx+rx+2))
        top=max(28,int(cy-ry-1)); bottom=min(WORLD_H-2,int(cy+ry+2))
        for cyi in range(top,bottom):
            for cxi in range(left,right):
                dx=(cxi-cx)/max(0.1,rx); dy=(cyi-cy)/max(0.1,ry)
                # Slight deterministic edge noise avoids perfect oval rooms.
                edge_noise = cave_rng.uniform(-0.10,0.10)
                if dx*dx + dy*dy < 1.0 + edge_noise:
                    grid[cyi][cxi]=AIR
                    if 0 <= cxi < WORLD_W and 0 <= cyi < WORLD_H:
                        t_layer[cyi][cxi] = AIR
                        tree_canopy_layer[cyi][cxi] = AIR

    def carve_tunnel(x1,y1,x2,y2,width=2.0):
        steps=max(1,int(math.hypot(x2-x1,y2-y1)*2))
        phase=cave_rng.random()*math.tau
        for step in range(steps+1):
            t=step/steps
            x=x1+(x2-x1)*t
            y=y1+(y2-y1)*t + math.sin(t*math.pi*2+phase)*0.85
            radius=width + 0.85*math.sin(t*math.pi*3+phase*0.7) + 0.25*math.sin(t*math.pi*7)
            carve_ellipse(x,y,radius,max(1.45,radius*0.76))

    for cx,cy,rx,ry in room_centres:
        # Keep chambers below the surface but leave a safe dirt/stone roof.
        cy=min(WORLD_H-5,max(33,cy))
        carve_ellipse(cx,cy,rx,ry)
        cave_rooms.append((cx,cy))
    # Main connected route across the world, with a few deep branches.
    for a,b in zip(cave_rooms,cave_rooms[1:]):
        carve_tunnel(a[0],a[1],b[0],b[1],cave_rng.uniform(1.7,2.5))
    for idx in (1,3,5,7):
        cx,cy=cave_rooms[idx]
        branch_x=max(4,min(WORLD_W-5,cx+cave_rng.choice((-1,1))*cave_rng.randint(7,13)))
        branch_y=min(WORLD_H-5,cy+cave_rng.randint(6,10))
        carve_tunnel(cx,cy,branch_x,branch_y,cave_rng.uniform(1.5,2.1))
        carve_ellipse(branch_x,branch_y,cave_rng.uniform(3.0,4.8),cave_rng.uniform(2.2,3.4))
    # Small isolated pockets make exploration less corridor-like.
    for _ in range(18):
        px=cave_rng.randint(6,WORLD_W-7)
        py=cave_rng.randint(38,WORLD_H-6)
        carve_ellipse(px,py,cave_rng.uniform(1.8,3.8),cave_rng.uniform(1.5,2.8))

    # Caves are intentionally dry: no natural underground water pools are generated.

    # Cave dressing: ceiling spikes, floor teeth, damp moss and rare luminous
    # crystal clusters. These are scenery-only (non-solid and intentionally
    # unobtainable), so they enrich caves without changing combat or recipes.
    decor_rng = random.Random(64064)
    for cy in range(30, WORLD_H - 2):
        for cx in range(2, WORLD_W - 2):
            if grid[cy][cx] != AIR or t_layer[cy][cx] != AIR:
                continue
            # A ceiling is a solid natural tile directly above the cave air.
            ceiling = grid[cy - 1][cx] in (STONE, COAL, IRON_ORE, GOLD_ORE, DIAMOND_ORE)
            floor = grid[cy + 1][cx] in (STONE, COAL, IRON_ORE, GOLD_ORE, DIAMOND_ORE)
            left_wall = grid[cy][cx - 1] in (STONE, COAL, IRON_ORE, GOLD_ORE, DIAMOND_ORE)
            right_wall = grid[cy][cx + 1] in (STONE, COAL, IRON_ORE, GOLD_ORE, DIAMOND_ORE)
            roll = decor_rng.random()
            if ceiling and roll < 0.075 and grid[cy + 1][cx] == AIR:
                t_layer[cy][cx] = STALACTITE
            elif floor and roll < 0.135 and grid[cy - 1][cx] == AIR:
                t_layer[cy][cx] = STALAGMITE
            elif (left_wall or right_wall) and roll < 0.19:
                t_layer[cy][cx] = GLOW_CRYSTAL if decor_rng.random() < 0.22 else CAVE_MOSS
            elif floor and roll < 0.22:
                t_layer[cy][cx] = CAVE_MOSS

    # Distinct cave-floor geology: mossy stone shelves and gravel-like patches
    # follow the natural cave floor, especially in larger chambers.
    cave_floor_rng = random.Random(71071)
    for cy in range(31, WORLD_H - 2):
        for cx in range(2, WORLD_W - 2):
            if grid[cy][cx] not in (STONE, COAL, IRON_ORE, GOLD_ORE, DIAMOND_ORE):
                continue
            if grid[cy - 1][cx] != AIR:
                continue
            if cave_floor_rng.random() < 0.16:
                grid[cy][cx] = CAVE_FLOOR

    rng_w = random.Random(2026)
    for y in range(28, WORLD_H - 2):
        for x in range(2, WORLD_W - 2):
            if grid[y][x] != STONE:
                continue
            r = rng_w.random()
            if y < 44:
                if r < 0.032:
                    grid[y][x] = COAL
                elif r < 0.052:
                    grid[y][x] = IRON_ORE
            elif y < 54:
                if r < 0.025:
                    grid[y][x] = COAL
                elif r < 0.052:
                    grid[y][x] = IRON_ORE
                elif r < 0.068:
                    grid[y][x] = GOLD_ORE
            else:
                if r < 0.042:
                    grid[y][x] = IRON_ORE
                elif r < 0.064:
                    grid[y][x] = GOLD_ORE
                elif r < 0.082:
                    grid[y][x] = DIAMOND_ORE

    # ------------------------------------------------------------------
    # Hand-built underground points of interest: a timber mineshaft and
    # an old stone dungeon. They are placed into existing cave networks,
    # not on top of the surface, and use existing blocks/inventory systems.
    # ------------------------------------------------------------------
    structure_rng = random.Random(65065)

    # Abandoned mineshaft: a genuinely accessible tunnel network.
    # The main corridor is three blocks wide with three blocks of headroom,
    # a solid plank floor, and supports placed outside the walking lane.
    gallery_left, gallery_right = 31, 67
    gallery_ceiling, gallery_floor_y = 46, 52
    walk_left, walk_right = gallery_left + 1, gallery_right - 1
    for xx in range(gallery_left, gallery_right + 1):
        for yy in range(gallery_ceiling + 1, gallery_floor_y):
            grid[yy][xx] = AIR
            if t_layer[yy][xx] in (CAVE_MOSS, GLOW_CRYSTAL, STALACTITE, STALAGMITE, LADDER, TORCH):
                t_layer[yy][xx] = AIR
            if tree_canopy_layer[yy][xx] != AIR:
                tree_canopy_layer[yy][xx] = AIR
        grid[gallery_floor_y][xx] = PLANKS
        t_layer[gallery_floor_y][xx] = AIR
        tree_canopy_layer[gallery_floor_y][xx] = AIR
    # Continuous decorative minecart track runs down the center of the plank
    # walkway. It is scenery-only, so it never catches the player's collision.
    for rail_x in range(walk_left + 1, walk_right):
        if rail_x not in (49, 55, 59):
            t_layer[gallery_floor_y - 1][rail_x] = RAIL
    # Regular timber arches, with posts at the outside edges so the player
    # never collides with supports while traversing the center lane.
    for frame_x in (34, 40, 46, 52, 58, 64):
        for xx in range(frame_x - 2, frame_x + 3):
            if gallery_left <= xx <= gallery_right:
                grid[gallery_ceiling][xx] = PLANKS
                t_layer[gallery_ceiling][xx] = AIR
        for post_x in (frame_x - 2, frame_x + 2):
            for yy in range(gallery_ceiling + 1, gallery_floor_y):
                grid[yy][post_x] = WOOD
                t_layer[yy][post_x] = AIR
        if frame_x in (40, 58):
            t_layer[gallery_ceiling + 1][frame_x] = TORCH
    # No ladder reaches the surface: the mineshaft is an abandoned underground
    # network. Timber pillars are drawn on the foreground/second layer so they
    # add depth without occupying the player's collision lane.
    for pillar_x in (35, 43, 51, 59, 65):
        for pillar_y in range(gallery_ceiling + 1, gallery_floor_y):
            if pillar_y in (gallery_ceiling + 1, gallery_floor_y - 1):
                tree_canopy_layer[pillar_y][pillar_x] = WOOD
        tree_canopy_layer[gallery_ceiling + 1][pillar_x] = WOOD
        tree_canopy_layer[gallery_ceiling + 2][pillar_x] = WOOD
    # Side drifts connect to the gallery but leave a two-block-wide passage.
    for shaft_x in (37, 60):
        for yy in range(gallery_ceiling + 2, min(WORLD_H - 5, 61)):
            for xx in (shaft_x, shaft_x + 1):
                if grid[yy][xx] in (STONE, CAVE_FLOOR, COAL, IRON_ORE, GOLD_ORE, DIAMOND_ORE):
                    grid[yy][xx] = AIR
                if t_layer[yy][xx] in (CAVE_MOSS, GLOW_CRYSTAL, STALACTITE, STALAGMITE):
                    t_layer[yy][xx] = AIR
            if yy % 3 == 0:
                grid[yy][shaft_x - 1] = WOOD
                grid[yy][shaft_x + 2] = WOOD
            if grid[yy][shaft_x] == AIR:
                t_layer[yy][shaft_x] = LADDER
        landing_y = min(WORLD_H - 3, 61)
        for xx in range(shaft_x - 1, shaft_x + 4):
            grid[landing_y][xx] = PLANKS
    # Two shallow timber storage alcoves open directly off the main gallery.
    # Their floors line up with the corridor, leaving a full two-block passage.
    for alcove_left, alcove_right in ((41, 45), (57, 61)):
        for yy in range(gallery_ceiling + 1, gallery_floor_y):
            for xx in range(alcove_left, alcove_right + 1):
                grid[yy][xx] = AIR
                t_layer[yy][xx] = AIR
                tree_canopy_layer[yy][xx] = AIR
        for xx in range(alcove_left, alcove_right + 1):
            grid[gallery_ceiling][xx] = PLANKS
        for xx in (alcove_left, alcove_right):
            for yy in range(gallery_ceiling + 1, gallery_floor_y):
                grid[yy][xx] = WOOD
        # Replace the bottom two side-wall posts with a wide open doorway.
        for yy in (gallery_ceiling + 1, gallery_ceiling + 2):
            grid[yy][(alcove_left + alcove_right) // 2] = AIR
        for xx in range(alcove_left + 1, alcove_right):
            t_layer[gallery_ceiling + 1][xx] = TORCH if xx == (alcove_left + alcove_right) // 2 else AIR

    # Chests sit on the floor with a clear two-block-high interaction space.
    mine_chest = None
    for cx in (49, 55):
        if grid[gallery_floor_y][cx] == PLANKS and grid[gallery_floor_y - 1][cx] == AIR and grid[gallery_floor_y - 2][cx] == AIR:
            mine_chest = (cx, gallery_floor_y - 1)
            break
    if mine_chest:
        t_layer[mine_chest[1]][mine_chest[0]] = CHEST
        generated_structure_chests.append((mine_chest[0], mine_chest[1],
            [("iron_ingot", 3), (TORCH, 6), ("bread", 2), (RAIL, 8)]))
    # A secondary cache makes the side alcove worth checking.
    cache_x, cache_y = 59, gallery_floor_y - 1
    if grid[gallery_floor_y][cache_x] == PLANKS and grid[cache_y][cache_x] == AIR:
        t_layer[cache_y][cache_x] = CHEST
        generated_structure_chests.append((cache_x, cache_y,
            [("coal", 8), ("iron_ingot", 2), ("arrow", 12), ("bread", 1)]))

    # Dungeon room: stone-brick shell embedded in the broad cave chamber.
    # The bottom-center doorway remains open so the room connects to tunnels.
    dungeon_left, dungeon_right = 90, 104
    dungeon_top, dungeon_floor = 42, 51
    # Ensure a continuous approach and a clear room volume before masonry is placed.
    for yy in range(dungeon_top - 1, dungeon_floor + 2):
        for xx in range(dungeon_left - 2, dungeon_right + 3):
            if 1 <= xx < WORLD_W - 1 and 29 <= yy < WORLD_H - 1:
                grid[yy][xx] = AIR
                t_layer[yy][xx] = AIR
                tree_canopy_layer[yy][xx] = AIR
    for xx in range(dungeon_left, dungeon_right + 1):
        grid[dungeon_top][xx] = STONE_BRICK
        if xx not in (96, 97, 98):
            grid[dungeon_floor][xx] = STONE_BRICK
    for yy in range(dungeon_top, dungeon_floor + 1):
        grid[yy][dungeon_left] = STONE_BRICK
        grid[yy][dungeon_right] = STONE_BRICK
    for yy in range(dungeon_top + 1, dungeon_floor):
        for xx in range(dungeon_left + 1, dungeon_right):
            grid[yy][xx] = AIR
            t_layer[yy][xx] = AIR
            tree_canopy_layer[yy][xx] = AIR
    # Buttresses and a connected stone approach anchor the room to the cave.
    for xx in (dungeon_left - 1, dungeon_right + 1):
        for yy in range(dungeon_top + 2, dungeon_floor + 2):
            if yy < WORLD_H - 1 and grid[yy][xx] == AIR:
                grid[yy][xx] = STONE_BRICK
    for xx in range(dungeon_left + 1, dungeon_right):
        if xx not in (96, 97, 98) and grid[dungeon_floor][xx] == AIR:
            grid[dungeon_floor][xx] = STONE_BRICK
    # Two interior pillars and a lintel give the chamber a readable dungeon silhouette.
    for px in (92, 102):
        for py in range(dungeon_top + 3, dungeon_floor):
            if grid[py][px] == AIR:
                t_layer[py][px] = STONE_BRICK
    for px in range(92, 103):
        if grid[dungeon_top + 2][px] == AIR and px not in (92, 102):
            t_layer[dungeon_top + 2][px] = STONE_BRICK
    # Decorative cracked masonry and moss inside the room.
    for xx in (92, 93, 101, 102):
        if grid[50][xx] == AIR:
            t_layer[50][xx] = CAVE_MOSS
    t_layer[46][93] = TORCH
    t_layer[46][101] = TORCH
    # A pair of chests makes the dungeon worth exploring without introducing
    # a new chest UI or breaking existing save serialization.
    for cx, loot in (
        (95, [("gold_ingot", 2), ("arrow", 8), ("bread", 2), ("iron_ingot", 2)]),
        (99, [("diamond", 1), ("coal", 6), ("rotten_flesh", 2), (TORCH, 5)]),
    ):
        cy = dungeon_floor - 1
        t_layer[cy][cx] = CHEST
        generated_structure_chests.append((cx, cy, loot))

    # Rare wall alcoves receive a little extra ore detail, making structures
    # feel connected to the geology rather than pasted onto a flat backdrop.
    for xx, yy in ((88, 47), (106, 46), (87, 49), (107, 49)):
        if grid[yy][xx] == STONE:
            grid[yy][xx] = structure_rng.choice((COAL, IRON_ORE, GOLD_ORE))

    for tx in range(4, WORLD_W - 4):
        biome = b_map[tx]
        sy = surface[tx]
        # Flora must be rooted in terrain, never suspended over a water tile.
        if grid[sy][tx] == WATER:
            continue
        if sy - 1 >= 0 and grid[sy - 1][tx] == AIR:
            if biome == "plains":
                if tx % 18 == 8:
                    if grid[sy][tx] in (GRASS, DIRT) and t_layer[sy - 1][tx] == AIR:
                        _stamp_tree(t_layer, tx, sy - 1, WOOD, LEAVES, 4)
                elif tx % 27 == 3:
                    if grid[sy][tx] in (GRASS, DIRT, SNOW_BLOCK) and t_layer[sy - 1][tx] == AIR:
                        _stamp_spruce(t_layer, tx, sy - 1, SPRUCE_WOOD, SPRUCE_LEAVES)
                else:
                    roll = rng_w.random()
                    if roll < 0.43:
                        t_layer[sy - 1][tx] = TALL_GRASS
                    elif roll < 0.61:
                        t_layer[sy - 1][tx] = FLOWER if rng_w.random() < 0.58 else BLUE_FLOWER
                    elif roll < 0.68:
                        t_layer[sy - 1][tx] = FERN
                    elif roll < 0.71:
                        t_layer[sy - 1][tx] = BUSH
            elif biome == "forest":
                if tx % 6 == 0:
                    kind_i = (tx // 6) % 3
                    if grid[sy][tx] in (GRASS, DIRT) and t_layer[sy - 1][tx] == AIR:
                        if kind_i == 0:
                            _stamp_tree(t_layer, tx, sy - 1, WOOD, LEAVES, 5)
                        elif kind_i == 1:
                            _stamp_tree(t_layer, tx, sy - 1, BIRCH_WOOD, BIRCH_LEAVES, 5)
                        else:
                            _stamp_spruce(t_layer, tx, sy - 1, SPRUCE_WOOD, SPRUCE_LEAVES)
                else:
                    roll = rng_w.random()
                    if roll < 0.36:
                        t_layer[sy - 1][tx] = TALL_GRASS
                    elif roll < 0.56:
                        t_layer[sy - 1][tx] = FLOWER if rng_w.random() < 0.55 else BLUE_FLOWER
                    elif roll < 0.68:
                        t_layer[sy - 1][tx] = FERN
                    elif roll < 0.75:
                        t_layer[sy - 1][tx] = BUSH
                    elif roll < 0.79:
                        t_layer[sy - 1][tx] = MUSHROOM
            elif biome == "desert":
                if tx % 7 == 5 and grid[sy][tx] == SAND:
                    h_c = 2 + (tx % 3 == 0)
                    for cy in range(sy - h_c, sy):
                        if 0 <= cy < WORLD_H and t_layer[cy][tx] == AIR:
                            t_layer[cy][tx] = CACTUS
            elif biome == "snow":
                if tx % 8 == 3:
                    if grid[sy][tx] == SNOW_BLOCK and t_layer[sy - 1][tx] == AIR:
                        _stamp_spruce(t_layer, tx, sy - 1, SPRUCE_WOOD, SPRUCE_LEAVES)
                else:
                    roll = rng_w.random()
                    if roll < 0.48:
                        t_layer[sy - 1][tx] = SNOW_LAYER
                    elif roll < 0.59:
                        t_layer[sy - 1][tx] = FERN

    # Keep snow tufts off the ice surface so the frozen lake remains readable.
    if b_map[frozen_x] == "snow":
        for fx in range(frozen_x - 2, frozen_x + 3):
            t_layer[surface[fx] - 1][fx] = AIR

    # ------------------------------------------------------------------
    # V88 structures: one compact surface house may appear in a world. A single door tile
    # anchors a detailed, custom pixel-art facade on the non-colliding scenery layer;
    # players interact with that exact tile to enter the separate top-down room scene.
    # Earlier V83 had several above-ground buildings; forest/snow surface
    # buildings and the extra shrine/waystone are intentionally omitted.
    # ------------------------------------------------------------------
    def stamp_surface_facade(kind, centre_x, loot):
        """Create a clean door anchor; the detailed house is rendered as one coherent sprite."""
        half_w = 4
        left, right = centre_x - half_w, centre_x + half_w
        if left < 2 or right >= WORLD_W - 2:
            return False
        levels = surface[left:right + 1]
        if max(levels) - min(levels) > 1:
            return False
        ground_y = min(levels)
        if ground_y < 12 or ground_y >= WORLD_H - 8:
            return False
        # Clear the full facade silhouette and a one-tile margin so trees/flora
        # cannot poke through the roof or windows.
        for xx in range(left - 1, right + 2):
            if not 0 <= xx < WORLD_W:
                continue
            for yy in range(max(1, ground_y - 10), min(WORLD_H, ground_y + 1)):
                t_layer[yy][xx] = AIR
                tree_canopy_layer[yy][xx] = AIR
        if kind == "plains_farmstead":
            title, style = "Old Farmhouse", "wood"
        else:
            title, style = "Desert Wayhouse", "sand"
        door_x, door_y = centre_x, ground_y - 1
        # The doorway is a one-tile scenery anchor; every wall, window and roof
        # around it is stamped into the ordinary world block grid.
        t_layer[door_y][door_x] = DOOR_CLOSED
        facade_id = f"{kind}:{door_x}:{door_y}"
        facade = {
            "id": facade_id, "title": title, "style": style,
            "door_x": door_x, "door_y": door_y, "base_y": ground_y,
            "loot": [[item, amount] for item, amount in loot],
            "level": 0, "repaired": False, "remodel": 0,
            "block_house": True, "built_by_player": False,
            "block_tiles": [], "wall_tiles": [],
        }
        if not _stamp_house_blocks_into(grid, t_layer, background_layer, facade, surface, clear_old=False):
            return False
        generated_facades.append(facade)
        return True

    # Some worlds are deliberately wild and have no surface house at all.
    # When one does appear, it is a single small landmark in a suitable biome.
    if structure_rng.random() < 0.64:
        if structure_rng.random() < 0.5:
            stamp_surface_facade("plains_farmstead", 48,
                [("bread", 2), ("wheat", 4), (TORCH, 4), ("apple", 1)])
        else:
            stamp_surface_facade("desert_ruin", 128,
                [("gold_ingot", 2), ("arrow", 8), (GLASS, 3), ("glow_crystal", 1)])

    # A crystal grotto cache is tucked into the existing eastern cave chamber.
    grotto_x, grotto_y = 123, 46
    # Ensure a stable floor and two clear tiles above the chest.
    grid[grotto_y + 1][grotto_x] = CAVE_FLOOR
    grid[grotto_y][grotto_x] = AIR
    grid[grotto_y - 1][grotto_x] = AIR
    t_layer[grotto_y][grotto_x] = CHEST
    t_layer[grotto_y - 2][grotto_x - 2] = GLOW_CRYSTAL
    t_layer[grotto_y - 2][grotto_x + 2] = GLOW_CRYSTAL
    generated_structure_chests.append((grotto_x, grotto_y,
        [("glow_crystal", 3), ("diamond", 1), ("gold_ingot", 2), (TORCH, 6)]))

    # Snow-biome ice cave: a small, naturally connected crystal-lined chamber
    # with a cache placed on a reinforced cave-floor tile.
    ice_x, ice_y = 151, 53
    grid[ice_y + 1][ice_x] = CAVE_FLOOR
    grid[ice_y][ice_x] = AIR
    grid[ice_y - 1][ice_x] = AIR
    t_layer[ice_y][ice_x] = CHEST
    t_layer[ice_y - 2][ice_x - 2] = GLOW_CRYSTAL
    t_layer[ice_y - 2][ice_x + 2] = GLOW_CRYSTAL
    t_layer[ice_y - 3][ice_x] = STALACTITE
    generated_structure_chests.append((ice_x, ice_y,
        [("glow_crystal", 2), ("iron_ingot", 3), ("diamond", 1), ("cooked_beef", 2)]))

    # A deep cache in the lower snow-region pocket rewards players who keep
    # exploring below the main cave route. The chamber is already carved.
    deep_x, deep_y = 137, 60
    grid[deep_y + 1][deep_x] = CAVE_FLOOR
    grid[deep_y][deep_x] = AIR
    grid[deep_y - 1][deep_x] = AIR
    t_layer[deep_y][deep_x] = CHEST
    t_layer[deep_y - 2][deep_x - 2] = GLOW_CRYSTAL
    t_layer[deep_y - 2][deep_x + 2] = GLOW_CRYSTAL
    generated_structure_chests.append((deep_x, deep_y,
        [("diamond", 2), ("gold_ingot", 3), ("glow_crystal", 2), ("arrow", 12)]))

    # A complete, non-colliding underground wall layer sits behind every
    # natural foreground tile. Mining the foreground reveals the wall; it can
    # then be mined independently, just like tree scenery. Ore cells always
    # have ordinary stone behind them so ore veins never repeat in the wall.
    ore_blocks = (COAL, IRON_ORE, GOLD_ORE, DIAMOND_ORE)
    for yy in range(WORLD_H - 1):
        for xx in range(WORLD_W):
            depth = yy - surface[xx]
            if depth > 1:
                front = grid[yy][xx]
                if front in ore_blocks or front in (STONE, COBBLESTONE):
                    # Ore veins always reveal plain stone behind them.
                    background_layer[yy][xx] = STONE
                elif front in (SAND, SANDSTONE):
                    background_layer[yy][xx] = SANDSTONE
                elif front in (SNOW_BLOCK, SNOW_LAYER):
                    background_layer[yy][xx] = SNOW_BLOCK if depth <= 5 else STONE
                elif front in (GRASS, DIRT, FARMLAND):
                    background_layer[yy][xx] = DIRT if depth <= 5 else STONE
                elif depth <= 5:
                    background_layer[yy][xx] = DIRT
                else:
                    background_layer[yy][xx] = STONE

    # Distinct crafted-looking wall backdrops behind the two structures make
    # their interiors read as built spaces instead of ordinary cave rock.
    for yy in range(40, 56):
        for xx in range(33, 65):
            if grid[yy][xx] == AIR and background_layer[yy][xx] != AIR:
                background_layer[yy][xx] = WOOD_WALL
    for yy in range(dungeon_top + 1, dungeon_floor):
        for xx in range(dungeon_left + 1, dungeon_right):
            background_layer[yy][xx] = STONE_WALL
    # Legacy discovery metadata remains empty in new worlds. V84's notebook is
    # freeform and never auto-populates from proximity to landmarks.
    global generated_discovery_sites
    generated_discovery_sites = []

    return grid, surface, t_layer, b_map

def _stamp_tree(t_layer, tx, base_y, log_b, leaf_b, trunk_h):
    for yy in range(base_y - trunk_h + 1, base_y + 1):
        if 0 <= yy < WORLD_H:
            t_layer[yy][tx] = log_b
    top = base_y - trunk_h
    for yy in range(top - 2, top + 2):
        for xx in range(tx - 2, tx + 3):
            if 0 <= xx < WORLD_W and 0 <= yy < WORLD_H:
                if abs(xx - tx) + abs(yy - (top - 0.5)) <= 3 and tree_canopy_layer[yy][xx] == AIR:
                    tree_canopy_layer[yy][xx] = leaf_b

def _stamp_spruce(t_layer, tx, base_y, log_b, leaf_b):
    trunk_h = 7
    for yy in range(base_y - trunk_h + 1, base_y + 1):
        if 0 <= yy < WORLD_H:
            t_layer[yy][tx] = log_b
    top = base_y - trunk_h
    tiers = [
        (top - 2, 0),
        (top - 1, 1),
        (top, 1),
        (top + 1, 2),
        (top + 2, 1),
        (top + 3, 2),
        (top + 4, 3),
    ]
    for yy, rad in tiers:
        for xx in range(tx - rad, tx + rad + 1):
            if 0 <= xx < WORLD_W and 0 <= yy < WORLD_H and tree_canopy_layer[yy][xx] == AIR:
                tree_canopy_layer[yy][xx] = leaf_b

def _grow_sapling_at(tx: int, ty: int, sapling_block: int):
    if sapling_block == BIRCH_SAPLING:
        _stamp_tree(tree_layer, tx, ty, BIRCH_WOOD, BIRCH_LEAVES, 5)
    elif sapling_block == SPRUCE_SAPLING:
        _stamp_spruce(tree_layer, tx, ty, SPRUCE_WOOD, SPRUCE_LEAVES)
    else:
        _stamp_tree(tree_layer, tx, ty, WOOD, LEAVES, 4)

def _pick_animal_name(kind, existing_animals=None):
    pool_source = animals if existing_animals is None else existing_animals
    used = {a.get("name") for a in pool_source if a.get("alive")}
    pool = CUTE_NAMES.get(kind, ["Buddy"])
    available = [n for n in pool if n not in used]
    return random.choice(available if available else pool)

def make_animal(kind, tx, ty, existing_animals=None):
    max_hp = 5 if kind in ("cow", "pig") else 4
    w, h = 38, 32
    ax = float(tx * TILE + (TILE - w) // 2)
    ay = float(ty * TILE - h)
    return {
        "kind": kind,
        "name": _pick_animal_name(kind, existing_animals),
        "wool_color": (random.choices(
            ["white", "light_gray", "gray", "black", "brown", "pink", "cyan", "magenta", "yellow"],
            weights=[72, 7, 5, 4, 4, 3, 2, 2, 1], k=1
        )[0] if kind == "sheep" else None),
        "pig_variant": (random.choices(["pink", "muddy", "crowned"], weights=[94, 5.5, 0.5], k=1)[0] if kind == "pig" else None),
        "x": ax, "y": ay, "sub_x": ax, "sub_y": ay,
        "w": w, "h": h, "hp": max_hp, "max_hp": max_hp, "alive": True,
        "flee_timer": 0.0, "flee_dir": random.choice([-1, 1]),
        "roam_timer": random.uniform(1.0, 3.0), "roam_dir": random.choice([-1, 0, 1]),
        "anim_t": random.uniform(0.0, 6.28), "hit_flash": 0.0,
        "vel_y": 0.0, "on_ground": False, "spawn_pop": 1.2, "shelter_pause": 0.0,
    }

def make_hostile(kind, tx, ty, slime_size=None):
    if kind == "slime":
        if slime_size is None:
            slime_size = random.choices([0, 1, 2], weights=[5, 3, 2], k=1)[0]
        slime_size = max(0, min(2, int(slime_size)))
        slime_stats = {
            0: (24, 20, 3, 98.0, 4.0),
            1: (36, 30, 6, 78.0, 6.0),
            2: (48, 40, 12, 60.0, 9.0),
        }
        w, h, hp, spd, dmg = slime_stats[slime_size]
    elif kind == "skeleton":
        w, h, hp, spd, dmg = 22, 62, 4, 82.0, 5.0
    else:
        w, h, hp, spd, dmg = 22, 62, 5, 92.0, 6.0
    hx = float(tx * TILE + (TILE - w) // 2)
    hy = float(ty * TILE - h)
    return {
        "kind": kind,
        "x": hx, "y": hy, "sub_x": hx, "sub_y": hy,
        "w": w, "h": h, "hp": hp, "max_hp": hp, "alive": True,
        "speed": spd, "damage": dmg, "dir": random.choice([-1, 1]),
        "anim_t": random.uniform(0.0, 6.28), "hit_flash": 0.0,
        "vel_y": 0.0, "on_ground": False,
        "attack_cd": 0.0, "hop_cd": random.uniform(0.6, 1.4),
        "bow_draw": 0.0,
        "slime_size": slime_size if kind == "slime" else 0,
        "split_flash": 0.0, "sun_burn_tick": random.uniform(0.0, 1.0), "burn_flash": 0.0,
    }

def split_slime_after_death(mob):
    """Split medium/large slimes into two smaller descendants."""
    if mob.get("kind") != "slime":
        return 0
    size = int(mob.get("slime_size", 1))
    if size <= 0:
        return 0
    child_size = size - 1
    spawned = 0
    center_x = mob["x"] + mob["w"] / 2
    floor_y = mob["y"] + mob["h"]
    child_w = {0: 24, 1: 36, 2: 48}[child_size]
    child_h = {0: 20, 1: 30, 2: 40}[child_size]
    available_children = max(0, MAX_HOSTILES - len([h for h in hostiles if h.get("alive")]))
    for direction in (-1, 1)[:available_children]:
        tx = max(1, min(WORLD_W - 2, int((center_x + direction * (mob["w"] * 0.42)) // TILE)))
        ty = max(1, min(WORLD_H - 2, int((floor_y - 2) // TILE)))
        child = make_hostile("slime", tx, ty, slime_size=child_size)
        child["x"] = child["sub_x"] = max(0.0, min(WORLD_W * TILE - child_w, center_x + direction * (mob["w"] * 0.42) - child_w / 2))
        child["y"] = child["sub_y"] = floor_y - child_h
        child["vel_y"] = -155.0
        child["on_ground"] = False
        child["dir"] = direction
        child["split_flash"] = 0.35
        child["spawn_pop"] = 0.25
        hostiles.append(child)
        spawned += 1
    say("The slime split into smaller slimes!")
    return spawned

def _find_surface_y_at(tx):
    for ty in range(2, WORLD_H - 2):
        if solid_at(tx, ty) and block_at(tx, ty - 1) == AIR and block_at(tx, ty - 2) == AIR and block_at(tx, ty - 3) == AIR:
            return ty
    return None

def is_daytime_now():
    if not settings.get("day_cycle", True):
        return True
    daylight = (math.sin(world_time * math.tau - math.pi / 2) + 1) / 2
    return daylight > 0.35

def spawn_daytime_animals(dt):
    global _SPAWN_TIMER
    if not is_daytime_now():
        return
    _SPAWN_TIMER -= dt
    if _SPAWN_TIMER > 0.0:
        return
    _SPAWN_TIMER = random.uniform(5.5, 9.0)

    alive_animals = [a for a in animals if a.get("alive")]
    if len(alive_animals) >= MAX_ANIMALS:
        return

    player_tx = player.centerx // TILE
    for _ in range(12):
        offset = random.randint(8, 28) * random.choice([-1, 1])
        tx = max(3, min(WORLD_W - 4, player_tx + offset))
        ty = _find_surface_y_at(tx)
        if ty is None or block_at(tx, ty) not in (GRASS, SNOW_BLOCK):
            continue
        spawn_rect = pygame.Rect(tx * TILE, ty * TILE - 32, 38, 32)
        if spawn_rect.colliderect(player):
            continue
        if any(a.get("alive") and math.hypot(a["x"] - spawn_rect.x, a["y"] - spawn_rect.y) < TILE * 3 for a in alive_animals):
            continue
        biome = biome_map[tx] if tx < len(biome_map) else "plains"
        if biome in ("desert", "ocean"):
            continue
        if biome == "forest":
            kind = random.choices(["cow", "sheep", "pig"], weights=[22, 43, 35], k=1)[0]
        elif biome == "snow":
            kind = random.choices(["cow", "sheep", "pig"], weights=[24, 68, 8], k=1)[0]
        else:
            kind = random.choices(["cow", "sheep", "pig"], weights=[38, 42, 20], k=1)[0]
        ent = make_animal(kind, tx, ty, animals)
        animals.append(ent)
        say(f"{ent['name']} the {kind} wandered into view!")
        break

def spawn_hostile_mobs(dt):
    global _HOSTILE_SPAWN_TIMER, hostiles
    hostiles = [h for h in hostiles if h.get("alive")]
    _HOSTILE_SPAWN_TIMER -= dt
    if _HOSTILE_SPAWN_TIMER > 0.0:
        return
    _HOSTILE_SPAWN_TIMER = 9.0 if not is_daytime_now() else 14.0
    if len(hostiles) >= MAX_HOSTILES:
        return

    night_now = not is_daytime_now()
    underground_now = (player.centery // TILE) > 32
    if not night_now and not underground_now:
        return

    player_tx = player.centerx // TILE
    for _ in range(8):
        offset = random.randint(12, 28) * random.choice([-1, 1])
        tx = max(4, min(WORLD_W - 5, player_tx + offset))
        ty = _find_surface_y_at(tx) if night_now else random.randint(34, WORLD_H - 5)
        if ty is None:
            continue
        if not solid_at(tx, ty) or block_at(tx, ty - 1) != AIR or block_at(tx, ty - 2) != AIR or block_at(tx, ty - 3) != AIR:
            continue
        if math.hypot((tx * TILE) - player.centerx, (ty * TILE) - player.centery) < TILE * 6:
            continue
        if underground_now:
            kind = random.choices(["slime", "zombie", "skeleton"], weights=[6, 2, 2], k=1)[0]
        else:
            kind = random.choices(["slime", "zombie", "skeleton"], weights=[3, 4, 3], k=1)[0]
        hostiles.append(make_hostile(kind, tx, ty))
        break

def update_weather(dt: float):
    global weather_state, weather_timer, weather_drops
    if not settings.get("weather_enabled", True):
        weather_state = "clear"
        weather_drops = []
        return

    weather_timer -= dt
    if weather_timer <= 0.0:
        p_tx = max(0, min(WORLD_W - 1, int(player.centerx // TILE)))
        p_biome = biome_map[p_tx] if p_tx < len(biome_map) else "plains"
        if weather_state != "clear":
            weather_state = "clear"
            weather_timer = random.uniform(22.0, 38.0)
            say("The weather cleared up.", 2.2)
        else:
            if p_biome == "snow":
                weather_state = "snow"
            elif p_biome == "desert":
                weather_state = "clear"
            else:
                weather_state = random.choice(["rain", "rain", "storm"])
            weather_timer = random.uniform(16.0, 28.0)
            if weather_state != "clear":
                say(f"Weather changed: {weather_state.title()}!", 2.4)

    if weather_state == "clear":
        weather_drops = []
        return

    target_drops = 130 if weather_state == "storm" else 85
    while len(weather_drops) < target_drops:
        weather_drops.append([
            random.uniform(-40, SCREEN_W + 40),
            random.uniform(-SCREEN_H, 0),
            random.uniform(420, 660) if weather_state != "snow" else random.uniform(95, 165),
            random.uniform(-90, -25) if weather_state == "storm" else (random.uniform(-25, 25) if weather_state == "snow" else -15.0),
        ])

    alive_drops = []
    for d in weather_drops:
        d[0] += d[3] * dt
        d[1] += d[2] * dt
        if d[1] <= SCREEN_H + 10 and -80 <= d[0] <= SCREEN_W + 80:
            alive_drops.append(d)
    weather_drops = alive_drops

def draw_weather():
    if weather_state == "clear" or not weather_drops:
        return
    if weather_state == "snow":
        for x, y, _, _ in weather_drops:
            pygame.draw.rect(screen, (242, 248, 255), (int(x), int(y), 4, 4))
    else:
        col = (155, 185, 225) if weather_state == "rain" else (130, 155, 200)
        length = 12 if weather_state == "rain" else 16
        for x, y, _, vx in weather_drops:
            pygame.draw.line(screen, col, (int(x), int(y)), (int(x + vx * 0.025), int(y + length)), 1)

_SUGAR_CANE_SCAN_TIMER = 0.0

def update_crops(dt: float):
    global _SUGAR_CANE_SCAN_TIMER
    to_remove = []
    # Register naturally generated or older-save sugar cane once per second.
    _SUGAR_CANE_SCAN_TIMER += max(0.0, dt)
    if _SUGAR_CANE_SCAN_TIMER >= 1.0:
        _SUGAR_CANE_SCAN_TIMER = 0.0
        for sy, row in enumerate(world):
            for sx, block in enumerate(row):
                if block == SUGAR_CANE and (sx, sy) not in crop_growth:
                    crop_growth[(sx, sy)] = 0.0
    for pos, timer in list(crop_growth.items()):
        tx, ty = pos
        b = block_at(tx, ty)
        if b == SUGAR_CANE:
            # Only the bottom segment owns the growth timer. Count the complete
            # stalk in both directions so stacked/player-placed cane can never
            # exceed three blocks total.
            if in_bounds(tx, ty + 1) and block_at(tx, ty + 1) == SUGAR_CANE:
                crop_growth[pos] = 0.0
                continue
            new_t = timer + dt
            if new_t >= 18.0:
                height = 1
                scan_y = ty - 1
                while in_bounds(tx, scan_y) and block_at(tx, scan_y) == SUGAR_CANE:
                    height += 1
                    scan_y -= 1
                if height < 3 and in_bounds(tx, ty - 1) and block_at(tx, ty - 1) == AIR and tree_layer[ty - 1][tx] == AIR:
                    set_block(tx, ty - 1, SUGAR_CANE)
                    crop_growth[(tx, ty - 1)] = 0.0
                crop_growth[pos] = 0.0
            else:
                crop_growth[pos] = new_t
            continue
        if b not in (WHEAT_CROP, CARROT_CROP) and tree_layer[ty][tx] not in SAPLING_BLOCKS:
            to_remove.append(pos)
            continue
        new_t = timer + dt
        crop_growth[pos] = new_t
        if tree_layer[ty][tx] in SAPLING_BLOCKS and new_t >= 10.0:
            sap_b = tree_layer[ty][tx]
            tree_layer[ty][tx] = AIR
            crop_growth.pop(pos, None)
            _grow_sapling_at(tx, ty, sap_b)
            say(f"{BLOCKS[sap_b]['name']} grew into a tree!", 2.0)
    for pos in to_remove:
        crop_growth.pop(pos, None)

def update_tree_regrowth(dt: float):
    """Regrow naturally harvested trees without overwriting player builds."""
    if not tree_regrowth:
        return
    for pos, state in list(tree_regrowth.items()):
        tx, base_y = pos
        if not in_bounds(tx, base_y) or not in_bounds(tx, base_y + 1):
            tree_regrowth.pop(pos, None)
            continue
        try:
            remaining = max(0.0, float(state[0]) - dt)
            sapling_type = int(state[1])
        except (TypeError, ValueError, IndexError):
            tree_regrowth.pop(pos, None)
            continue
        tree_regrowth[pos] = [remaining, sapling_type]
        if remaining > 0.0:
            continue
        # Only regrow on the original soil and in a clear vertical space.
        if world[base_y + 1][tx] not in (GRASS, DIRT, FARMLAND, SNOW_BLOCK):
            tree_regrowth.pop(pos, None)
            continue
        clear = True
        for yy in range(max(0, base_y - 8), base_y + 1):
            b = tree_layer[yy][tx]
            canopy_b = tree_canopy_layer[yy][tx]
            if b not in (AIR, LEAVES, BIRCH_LEAVES, SPRUCE_LEAVES) or canopy_b != AIR:
                clear = False
                break
            if world[yy][tx] != AIR:
                clear = False
                break
        if not clear:
            # Keep the tree queued; it can grow once the obstruction is removed.
            tree_regrowth[pos][0] = 0.0
            continue
        for yy in range(max(0, base_y - 8), base_y + 1):
            if tree_layer[yy][tx] in LEAVES_BLOCKS:
                tree_layer[yy][tx] = AIR
            tree_canopy_layer[yy][tx] = AIR
        _grow_sapling_at(tx, base_y, sapling_type)
        tree_regrowth.pop(pos, None)
        mark_map_dirty()
        play_sound("place")
        say("A harvested tree has grown back!", 2.4)

def get_furnace_entry(tx: int, ty: int) -> dict:
    key = f"{tx},{ty}"
    if key not in furnace_inventories:
        furnace_inventories[key] = {
            "pos": (tx, ty),
            "input": None,
            "fuel": None,
            "output": None,
            "progress": 0.0,
            "burn_left": 0.0,
            "burn_max": 0.0,
        }
    return furnace_inventories[key]

def _sync_open_furnace_to_store():
    pos = furnace_state.get("pos")
    if pos is not None:
        entry = get_furnace_entry(pos[0], pos[1])
        for k in ("input", "fuel", "output", "progress", "burn_left", "burn_max"):
            entry[k] = furnace_state[k]

def _tick_single_furnace(fstate: dict, dt: float):
    inp = fstate["input"]
    fuel = fstate["fuel"]
    out = fstate["output"]

    recipe = None
    if inp is not None and inp[1] > 0:
        recipe = SMELT_RECIPES.get(inp[0])

    can_smelt = False
    if recipe is not None:
        out_item, out_cnt = recipe
        if out is None or (out[0] == out_item and out[1] + out_cnt <= max_stack_for(out_item)):
            can_smelt = True

    if fstate["burn_left"] > 0:
        fstate["burn_left"] = max(0.0, fstate["burn_left"] - dt)
        if can_smelt:
            fstate["progress"] += dt / 3.0
            if fstate["progress"] >= 1.0:
                fstate["progress"] = 0.0
                out_item, out_cnt = recipe
                inp[1] -= 1
                if inp[1] <= 0:
                    fstate["input"] = None
                if out is None:
                    fstate["output"] = [out_item, out_cnt]
                else:
                    out[1] += out_cnt
                play_sound("craft")
        else:
            fstate["progress"] = 0.0
    else:
        fstate["progress"] = 0.0
        if can_smelt and fuel is not None and fuel[1] > 0:
            fuel_val = FUEL_ITEMS.get(fuel[0], 0)
            if fuel_val > 0:
                fuel[1] -= 1
                if fuel[1] <= 0:
                    fstate["fuel"] = None
                fstate["burn_max"] = fuel_val * 3.5
                fstate["burn_left"] = fstate["burn_max"]

def update_furnace(dt: float):
    _sync_open_furnace_to_store()
    if furnace_inventories:
        for entry in list(furnace_inventories.values()):
            _tick_single_furnace(entry, dt)
        pos = furnace_state.get("pos")
        if pos is not None:
            key = f"{pos[0]},{pos[1]}"
            if key in furnace_inventories:
                entry = furnace_inventories[key]
                for k in ("input", "fuel", "output", "progress", "burn_left", "burn_max"):
                    furnace_state[k] = entry[k]
    else:
        _tick_single_furnace(furnace_state, dt)

def trigger_held_item_popup(slot_idx=None):
    global held_popup_text, held_popup_timer
    idx = selected_slot if slot_idx is None else slot_idx
    if 0 <= idx < len(HOTBAR) and HOTBAR[idx] is not None:
        held_popup_text = item_label(HOTBAR[idx])
        held_popup_timer = HELD_POPUP_DURATION
    else:
        held_popup_text = ""
        held_popup_timer = 0.0

def set_selected_slot(idx):
    global selected_slot
    if 0 <= idx < len(HOTBAR):
        selected_slot = idx
        trigger_held_item_popup(idx)

def open_pause_menu():
    global pause_menu_open, mining_target, mining_progress
    if inventory_open or furnace_open:
        close_ui()
    mining_target, mining_progress = None, 0.0
    pause_menu_open = True

def close_pause_menu():
    global pause_menu_open
    pause_menu_open = False

def block_at(tx, ty):
    if not in_bounds(tx, ty):
        return STONE if ty >= WORLD_H else AIR
    return world[ty][tx]

def set_block(tx, ty, block):
    if in_bounds(tx, ty):
        previous = world[ty][tx]
        world[ty][tx] = block
        if previous == WATER and block != WATER:
            _WATER_SOURCE_TILES.discard((tx, ty))
            _WATER_FLOW_LEVELS.pop((tx, ty), None)
        if previous == SUGAR_CANE and block != SUGAR_CANE:
            crop_growth.pop((tx, ty), None)

def _plant_supported_at(tx: int, ty: int, plant_block: int) -> bool:
    if not in_bounds(tx, ty):
        return False
    below_w = block_at(tx, ty + 1)
    below_t = (tree_canopy_layer[ty + 1][tx] if in_bounds(tx, ty + 1) and tree_canopy_layer[ty + 1][tx] != AIR
               else (tree_layer[ty + 1][tx] if in_bounds(tx, ty + 1) else AIR))
    if plant_block == CACTUS:
        return below_w == SAND or below_t == CACTUS
    if plant_block == SUGAR_CANE:
        if below_w == SUGAR_CANE or below_t == SUGAR_CANE:
            return True
        soil_ok = below_w in (GRASS, DIRT, SAND)
        water_adjacent = any(in_bounds(nx, ty + 1) and block_at(nx, ty + 1) == WATER for nx in (tx - 1, tx + 1))
        return soil_ok and water_adjacent
    if plant_block in (WHEAT_CROP, CARROT_CROP):
        return below_w == FARMLAND
    if plant_block in SAPLING_BLOCKS:
        return below_w in (GRASS, DIRT, FARMLAND, SNOW_BLOCK)
    if plant_block in (TALL_GRASS, FLOWER):
        return below_w in (GRASS, DIRT, FARMLAND, SNOW_BLOCK)
    if plant_block == SNOW_LAYER:
        return below_w in (GRASS, DIRT, STONE, COBBLESTONE, STONE_BRICK, SNOW_BLOCK, WOOD, BIRCH_WOOD, SPRUCE_WOOD, PLANKS, BIRCH_PLANKS, SPRUCE_PLANKS) or solid_at(tx, ty + 1)
    return solid_at(tx, ty + 1)

def _break_single_plant(tx: int, ty: int, plant_block: int):
    growth_val = crop_growth.pop((tx, ty), 0.0)
    player_placed_cacti.discard((tx, ty))
    spawn_block_particles(tx, ty, plant_block)
    play_sound(f"break_{_block_material(plant_block)}")
    if plant_block == WHEAT_CROP:
        grown = growth_val >= 8.0
        collect_resource("wheat", 2 if grown else 1)
        collect_resource("wheat_seeds", 1)
    elif plant_block == CARROT_CROP:
        grown = growth_val >= 8.0
        collect_resource("carrot", 2 if grown else 1)
    elif plant_block == TALL_GRASS:
        if random.random() < 0.35:
            collect_resource("wheat_seeds", 1)
    elif plant_block == SNOW_LAYER:
        collect_resource("snowball", 1)
    else:
        drop = BLOCKS.get(plant_block, {}).get("drop")
        if drop is not None:
            if isinstance(drop, int):
                collect_block(drop)
            else:
                collect_resource(drop, 1)

def break_unsupported_plants_above(tx: int, broken_y: int):
    if not in_bounds(tx, broken_y):
        return
    for yy in range(broken_y - 1, -1, -1):
        w_b = block_at(tx, yy)
        if w_b in PLANT_BLOCKS and not _plant_supported_at(tx, yy, w_b):
            set_block(tx, yy, AIR)
            _break_single_plant(tx, yy, w_b)

        t_b = tree_layer[yy][tx]
        if t_b in PLANT_BLOCKS and not _plant_supported_at(tx, yy, t_b):
            tree_layer[yy][tx] = AIR
            _break_single_plant(tx, yy, t_b)
        elif w_b == AIR and t_b not in PLANT_BLOCKS:
            break

def max_stack_for(item):
    if is_tool_item(item):
        return 1
    return MAX_STACK

def add_to_hotbar(item):
    if item in HOTBAR:
        return
    for i, slot in enumerate(HOTBAR):
        if slot is None:
            HOTBAR[i] = item
            return

def collect_block(block):
    if block == AIR:
        return
    inventory[block] = inventory.get(block, 0) + 1
    if block in PLACEABLE:
        add_to_hotbar(block)
    if inventory_open:
        add_item_to_ui_slots(block, 1)

def collect_resource(item_name, amount):
    global has_pickaxe
    if amount <= 0:
        return
    resources[item_name] = resources.get(item_name, 0) + amount
    if is_tool_item(item_name):
        ensure_tool_durability(item_name, force_full=True)
    if item_name == "wooden_pickaxe":
        has_pickaxe = True
    add_to_hotbar(item_name)
    if inventory_open:
        add_item_to_ui_slots(item_name, amount)

def spawn_dropped_item(item, amount=1):
    """Create a small physical pickup that falls, settles and can be collected."""
    if item is None or amount <= 0:
        return
    dropped_items.append({
        "item": item, "count": int(amount),
        "x": float(player.centerx - 6), "y": float(player.centery - 5),
        "vx": random.uniform(-105.0, 105.0), "vy": -145.0,
        "life": 180.0, "phase": random.random() * math.tau,
    })

def update_dropped_items(dt):
    alive = []
    for drop in dropped_items:
        drop["life"] -= dt
        drop["vy"] = min(850.0, drop["vy"] + GRAVITY * 0.72 * dt)
        drop["x"] += drop["vx"] * dt
        drop["y"] += drop["vy"] * dt
        drop["vx"] *= max(0.0, 1.0 - 2.0 * dt)
        rect = pygame.Rect(round(drop["x"]), round(drop["y"]), 14, 14)
        for tile_rect in colliding_tiles(rect):
            if drop["vy"] > 0 and rect.bottom > tile_rect.top:
                rect.bottom = tile_rect.top
                drop["y"] = float(rect.y)
                drop["vy"] = 0.0
            elif drop["vy"] < 0 and rect.top < tile_rect.bottom:
                rect.top = tile_rect.bottom
                drop["y"] = float(rect.y)
                drop["vy"] = 0.0
        drop_rect = pygame.Rect(round(drop["x"]), round(drop["y"]), 14, 14)
        if drop_rect.colliderect(player.inflate(22, 18)):
            item, count = drop["item"], drop["count"]
            if isinstance(item, int):
                collect_block(item)
            else:
                collect_resource(item, count)
            play_sound("item_drop")
            continue
        if drop["life"] > 0:
            alive.append(drop)
    dropped_items[:] = alive

def draw_dropped_items():
    for drop in dropped_items:
        bob = int(math.sin(pygame.time.get_ticks() / 190.0 + drop.get("phase", 0.0)) * 2)
        x = int(drop["x"] - camera_x)
        y = int(drop["y"] - camera_y) + bob
        if -24 <= x <= SCREEN_W + 24 and -24 <= y <= SCREEN_H + 24:
            pygame.draw.ellipse(screen, (35, 39, 42), (x + 1, y + 11, 13, 4))
            icon = get_item_icon(drop["item"], 12)
            if icon is not None:
                screen.blit(icon, (x + 1, y))
            else:
                pygame.draw.rect(screen, (235, 230, 208), (x + 3, y + 2, 8, 8))

def add_item_to_ui_slots(item, amount):
    rem = amount
    mstack = max_stack_for(item)
    for slot in hotbar_stacks:
        if slot is not None and slot[0] == item and slot[1] < mstack:
            take = min(rem, mstack - slot[1])
            slot[1] += take
            rem -= take
            if rem <= 0:
                return
    for slot in inv_slots:
        if slot is not None and slot[0] == item and slot[1] < mstack:
            take = min(rem, mstack - slot[1])
            slot[1] += take
            rem -= take
            if rem <= 0:
                return
    for i, slot in enumerate(inv_slots):
        if slot is None:
            take = min(rem, mstack)
            inv_slots[i] = [item, take]
            rem -= take
            if rem <= 0:
                return
    for i, slot in enumerate(hotbar_stacks):
        if slot is None:
            take = min(rem, mstack)
            hotbar_stacks[i] = [item, take]
            rem -= take
            if rem <= 0:
                return

def sync_dicts_from_ui_slots():
    global has_pickaxe
    new_inv = {b: 0 for b in BLOCKS}
    new_res = {k: 0 for k in resources}
    all_lists = [inv_slots, hotbar_stacks, equipped_slots]
    if drag_stack is not None:
        all_lists.append([drag_stack])
    if craft_grid:
        all_lists.append(craft_grid)
    _sync_open_furnace_to_store()
    for a_key in ARMOR_SLOTS:
        if armor_slots.get(a_key) is not None:
            all_lists.append([armor_slots[a_key]])
    if offhand_slot is not None:
        all_lists.append([offhand_slot])

    for lst in all_lists:
        for slot in lst:
            if slot is None:
                continue
            it, cnt = slot[0], slot[1]
            if cnt <= 0:
                continue
            if isinstance(it, int):
                new_inv[it] = new_inv.get(it, 0) + cnt
            else:
                new_res[it] = new_res.get(it, 0) + cnt

    for b, v in new_inv.items():
        inventory[b] = v
    for k, v in new_res.items():
        resources[k] = v
    has_pickaxe = has_pickaxe or resources.get("wooden_pickaxe", 0) > 0

    for i in range(HOTBAR_SLOTS):
        hs = hotbar_stacks[i]
        if hs is not None and hs[1] > 0:
            HOTBAR[i] = hs[0]
        elif HOTBAR[i] is not None and item_count(HOTBAR[i]) <= 0:
            HOTBAR[i] = None

def rebuild_ui_slots_from_dicts():
    global inv_slots, hotbar_stacks
    inv_slots = [None for _ in range(INV_SLOT_COUNT)]
    hotbar_stacks = [None for _ in range(HOTBAR_SLOTS)]

    used = {}
    for a_key in ARMOR_SLOTS:
        asl = armor_slots.get(a_key)
        if asl is not None and asl[1] > 0:
            used[asl[0]] = used.get(asl[0], 0) + asl[1]
    if offhand_slot is not None and offhand_slot[1] > 0:
        used[offhand_slot[0]] = used.get(offhand_slot[0], 0) + offhand_slot[1]
    for esl in equipped_slots:
        if esl is not None and esl[1] > 0:
            used[esl[0]] = used.get(esl[0], 0) + esl[1]

    for i, hb_item in enumerate(HOTBAR):
        if hb_item is not None:
            avail = item_count(hb_item) - used.get(hb_item, 0)
            if avail > 0:
                cnt = min(avail, max_stack_for(hb_item))
                hotbar_stacks[i] = [hb_item, cnt]
                if not creative_mode:
                    used[hb_item] = used.get(hb_item, 0) + cnt

    slot_idx = 0
    for b in INVENTORY_BLOCKS:
        rem = inventory.get(b, 0) - used.get(b, 0)
        while rem > 0 and slot_idx < INV_SLOT_COUNT:
            take = min(rem, max_stack_for(b))
            inv_slots[slot_idx] = [b, take]
            slot_idx += 1
            rem -= take

    for name in RESOURCE_ITEMS:
        rem = resources.get(name, 0) - used.get(name, 0)
        while rem > 0 and slot_idx < INV_SLOT_COUNT:
            take = min(rem, max_stack_for(name))
            inv_slots[slot_idx] = [name, take]
            slot_idx += 1
            rem -= take

def item_key_to_str(item):
    return f"b:{item}" if isinstance(item, int) else f"r:{item}"

def str_to_item_key(key):
    if isinstance(key, int):
        return key
    if isinstance(key, str) and key.startswith("b:"):
        return int(key[2:])
    if isinstance(key, str) and key.startswith("r:"):
        return key[2:]
    return key

def get_chest_slots(tx, ty):
    key = f"{tx},{ty}"
    size = TOMBSTONE_SLOTS if block_at(tx, ty) == TOMBSTONE else CHEST_SLOTS
    if key not in chest_inventories:
        chest_inventories[key] = [None for _ in range(size)]
    elif len(chest_inventories[key]) < size:
        chest_inventories[key].extend([None] * (size - len(chest_inventories[key])))
    return chest_inventories[key]

def near_block_type(target_block):
    px, py = player_tile_center()
    for dy in range(-4, 5):
        for dx in range(-4, 5):
            tx, ty = px + dx, py + dy
            if in_bounds(tx, ty) and (world[ty][tx] == target_block or tree_layer[ty][tx] == target_block):
                return True
    return False

def init_crafting_grid():
    global craft_grid, craft_grid_size, craft_output
    new_size = 3 if near_block_type(CRAFTING_TABLE) else 2
    craft_grid_size = new_size
    craft_grid = [None for _ in range(new_size * new_size)]
    craft_output = None
    update_craft_output()

def _trim_grid_2d(matrix):
    rows = len(matrix)
    cols = len(matrix[0]) if rows > 0 else 0
    top, bottom = 0, rows - 1
    left, right = 0, cols - 1
    while top <= bottom and all(matrix[top][c] is None for c in range(cols)):
        top += 1
    while bottom >= top and all(matrix[bottom][c] is None for c in range(cols)):
        bottom -= 1
    while left <= right and all(matrix[r][left] is None for r in range(top, bottom + 1)):
        left += 1
    while right >= left and all(matrix[r][right] is None for r in range(top, bottom + 1)):
        right -= 1
    if top > bottom or left > right:
        return []
    return [row[left:right + 1] for row in matrix[top:bottom + 1]]

def update_craft_output():
    global craft_output
    if not craft_grid:
        craft_output = None
        return
    matrix = []
    for r in range(craft_grid_size):
        row = []
        for c in range(craft_grid_size):
            sl = craft_grid[r * craft_grid_size + c]
            row.append(sl[0] if sl is not None and sl[1] > 0 else None)
        matrix.append(row)
    trimmed = _trim_grid_2d(matrix)
    if not trimmed:
        craft_output = None
        return
    th, tw = len(trimmed), len(trimmed[0])
    has_table = near_block_type(CRAFTING_TABLE)
    for rw, rh, pattern, out_item, out_cnt in RECIPES:
        if rw > craft_grid_size or rh > craft_grid_size:
            continue
        if (rw > 2 or rh > 2) and not has_table:
            continue
        if tw == rw and th == rh and trimmed == pattern:
            craft_output = [out_item, out_cnt]
            return
    craft_output = None

def consume_crafting_ingredients():
    for i, sl in enumerate(craft_grid):
        if sl is not None:
            sl[1] -= 1
            if sl[1] <= 0:
                craft_grid[i] = None
    update_craft_output()

def open_chest(tx, ty):
    global open_chest_pos, furnace_open, inventory_open, inv_active_tab, drag_stack, drag_source, drag_visited_slots, craft_auto_divided_slots
    get_chest_slots(tx, ty)
    open_chest_pos = (tx, ty)
    furnace_open = False
    inv_active_tab = "main"
    drag_stack = None
    drag_source = None
    drag_visited_slots = []
    craft_auto_divided_slots = set()
    rebuild_ui_slots_from_dicts()
    inventory_open = True
    say(("Opened Tombstone. Recover your belongings!" if block_at(tx, ty) == TOMBSTONE else "Opened Chest. Shift-click or drag stacks to transfer!"))

def open_furnace(tx, ty):
    global furnace_open, open_chest_pos, inventory_open, inv_active_tab, drag_stack, drag_source, drag_visited_slots, craft_auto_divided_slots
    _sync_open_furnace_to_store()
    entry = get_furnace_entry(tx, ty)
    furnace_state["pos"] = (tx, ty)
    for k in ("input", "fuel", "output", "progress", "burn_left", "burn_max"):
        furnace_state[k] = entry[k]
    furnace_open = True
    open_chest_pos = None
    inv_active_tab = "main"
    drag_stack = None
    drag_source = None
    drag_visited_slots = []
    craft_auto_divided_slots = set()
    rebuild_ui_slots_from_dicts()
    inventory_open = True
    say("Opened Furnace: place smeltable item + fuel (Coal/Wood/Planks/Stick).")

def open_inventory_ui(from_crafting_table=False):
    global open_chest_pos, furnace_open, inventory_open, inv_active_tab, drag_stack, drag_source, drag_visited_slots, craft_auto_divided_slots
    open_chest_pos = None
    furnace_open = False
    inv_active_tab = "main"
    drag_stack = None
    drag_source = None
    drag_visited_slots = []
    craft_auto_divided_slots = set()
    rebuild_ui_slots_from_dicts()
    init_crafting_grid()
    inventory_open = True
    if from_crafting_table:
        say("Opened Crafting Table (3x3).")

def close_ui():
    global inventory_open, open_chest_pos, furnace_open, inv_active_tab, drag_stack, drag_source, craft_grid, craft_output, drag_visited_slots, craft_auto_divided_slots
    if craft_grid:
        for sl in craft_grid:
            if sl is not None and sl[1] > 0:
                add_item_to_ui_slots(sl[0], sl[1])
    if drag_stack is not None and drag_stack[1] > 0:
        add_item_to_ui_slots(drag_stack[0], drag_stack[1])
    drag_stack = None
    drag_source = None
    drag_visited_slots = []
    craft_auto_divided_slots = set()
    craft_grid = []
    craft_output = None
    inv_active_tab = "main"
    sync_dicts_from_ui_slots()
    globals()["creative_cat_search_active"] = False
    open_chest_pos = None
    furnace_open = False
    inventory_open = False

def get_container_list(container_name):
    global offhand_slot
    if container_name == "inv":
        return inv_slots
    if container_name == "hotbar":
        return hotbar_stacks
    if container_name == "craft":
        return craft_grid
    if container_name == "equipped":
        return equipped_slots
    if container_name == "chest" and open_chest_pos is not None:
        return get_chest_slots(open_chest_pos[0], open_chest_pos[1])
    if container_name.startswith("furnace:"):
        fk = container_name.split(":", 1)[1]
        if fk in ("input", "fuel", "output"):
            return [furnace_state.get(fk)]
    if container_name.startswith("armor:"):
        a_key = container_name.split(":", 1)[1]
        if a_key in armor_slots:
            return [armor_slots[a_key]]
    if container_name == "offhand":
        return [offhand_slot]
    return None

def _get_slot_value(container_name, idx):
    if container_name.startswith("furnace:"):
        return furnace_state.get(container_name.split(":", 1)[1])
    if container_name.startswith("armor:"):
        return armor_slots.get(container_name.split(":", 1)[1])
    if container_name == "offhand":
        return offhand_slot
    lst = get_container_list(container_name)
    if lst is not None and 0 <= idx < len(lst):
        return lst[idx]
    return None

# Restored module-level world and gameplay state.
inv_active_tab: str = "main"

INV_SLOT_COUNT = 27

inv_slots: list[list | None] = [None for _ in range(INV_SLOT_COUNT)]

hotbar_stacks: list[list | None] = [None for _ in range(HOTBAR_SLOTS)]

drag_stack: list | None = None

drag_source: tuple[str, int] | None = None

drag_start_pos: tuple[int, int] | None = None

drag_moved: bool = False

drag_visited_slots: list[tuple[str, int]] = []

craft_auto_divided_slots: set[int] = set()

last_click_time: float = 0.0

last_click_slot: tuple[str, int] | None = None

craft_grid: list[list | None] = []

craft_grid_size: int = 3

craft_output: list | None = None

in_start_menu: bool = True

creative_mode = False

start_menu_mode = "Survival"

respawn_point = None

auto_jump_enabled = True

auto_jump_cooldown = 0.0

creative_catalog_page = 0

creative_cat_selected = "All"

creative_cat_search = ""

creative_cat_search_active = False

creative_cat_ui_page = 0

tombstone_page = 0

dropped_items: list[dict] = []

item_hold_started = None

item_hold_slot = None

RECIPES = _build_recipes()

_SPAWN_TIMER = 2.0

_HOSTILE_SPAWN_TIMER = 5.0

MAX_ANIMALS = 12

MAX_HOSTILES = 4

hostiles: list[dict] = []

arrows: list[dict] = []

world, surface_map, tree_layer, biome_map = make_world()
spawn_ocean_fish_entities()

PLAYER_W, PLAYER_H = 22, TILE * 2

player = pygame.Rect(24 * TILE, (surface_map[24] - 3) * TILE, PLAYER_W, PLAYER_H)

player_sub_x = float(player.x)

player_sub_y = float(player.y)

player_vel_x = 0.0

player_vel_y = 0.0

on_ground = False

facing = 1

inventory = {block: 0 for block in BLOCKS}

resources = {k: 0 for k in RESOURCE_ITEMS}

selected_slot = 0

has_pickaxe = False

inventory_open = False

particles = []

animals = [
    make_animal("cow", 24, surface_map[24], []),
    make_animal("sheep", 52, surface_map[52], []),
    make_animal("cow", 142, surface_map[142], []),
]

fall_start_y = player.bottom

was_airborne = False

player_anim_time = 0.0

attack_cooldown = 0.0

bow_cooldown = 0.0

arm_swing_timer = 0.0

arm_swing_kind = "mine"

mining_swing_clock = 0.0

health = 100.0

hunger = 100.0

xp_progress = 0.0

world_time = 0.25

message = "Welcome to Everdeep! Press X for your offhand light."

message_timer = 5.0

camera_x = 0.0

camera_y = 0.0

mining_target = None

mining_progress = 0.0

mining_duration = 0.42

last_hunger_tick = 0.0

starvation_timer = 0.0

starvation_damage_tick = 0.0

STARVATION_GRACE_SECONDS = 360.0

game_over = False

# Damage-screen flash state must exist before the first gameplay frame.
damage_flash_timer = 0.0

crop_growth: dict[tuple[int, int], float] = {}

tree_regrowth: dict[tuple[int, int], list] = {}

recipe_book_page = 0

weather_state = "clear"

weather_timer = 18.0

weather_drops: list[list[float]] = []

def main():
    global screen
    global damage_flash_timer
    global selected_slot, world_time, message_timer, attack_cooldown, bow_cooldown
    global arm_swing_timer, arm_swing_kind, camera_x, camera_y
    global mining_target, mining_progress, last_hunger_tick, hunger, starvation_timer, starvation_damage_tick
    global drag_stack, drag_source, drag_start_pos, drag_moved, drag_visited_slots, craft_auto_divided_slots
    global last_click_time, last_click_slot, auto_save_timer, held_popup_timer, _minimap_refresh_timer
    global full_map_pan_x, full_map_pan_y, full_map_zoom, recipe_book_page, start_menu_settings_open
    global auto_jump_enabled, tombstone_page, item_hold_started, item_hold_slot, start_menu_mode
    global creative_cat_search, creative_cat_search_active, creative_cat_ui_page
    global journal_open, journal_text, journal_cursor, journal_scroll

    mark_map_dirty()
    update_exploration_visibility(force=True)
    _init_sounds()

    running = True
    while running:
        dt = min(clock.tick(FPS) / 1000.0, 0.05)
        if damage_flash_timer > 0:
            damage_flash_timer = max(0.0, damage_flash_timer - dt)
        if message_timer > 0:
            message_timer = max(0.0, message_timer - dt)
        if held_popup_timer > 0:
            held_popup_timer = max(0.0, held_popup_timer - dt)

        if in_start_menu:
            update_menu_music()
            tick_music_transition(dt)
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    start_btn, load_btn, settings_btn, export_btn, import_btn, mode_btn = draw_start_menu()
                    if start_menu_settings_open:
                        panel = pygame.Rect(SCREEN_W // 2 - 230, 356, 460, 260)
                        setting_rows = [
                            ("sound_enabled", "Sound effects"),
                            ("music_enabled", "Music"),
                            ("day_cycle", "Day / night cycle"),
                            ("weather_enabled", "Weather"),
                            ("show_recipes", "Recipe book"),
                            ("show_minimap", "Minimap"),
                            ("auto_save", "Auto-save"),
                            ("music_volume", "Music Vol"),
                        ]
                        back = pygame.Rect(panel.centerx - 70, panel.bottom - 34, 140, 26)
                        if back.collidepoint(event.pos):
                            start_menu_settings_open = False
                        else:
                            for idx, (key, _label) in enumerate(setting_rows):
                                col, row = idx % 2, idx // 2
                                rr = pygame.Rect(panel.x + 22 + col * 212, panel.y + 44 + row * 42, 196, 34)
                                if rr.collidepoint(event.pos):
                                    if key == "music_volume":
                                        vols = [0.20, 0.42, 0.65, 0.85, 1.0]
                                        cur_v = float(settings.get("music_volume", 0.42))
                                        nxt = next((v for v in vols if v > cur_v + 0.02), vols[0])
                                        settings["music_volume"] = nxt
                                        update_menu_music()
                                    else:
                                        settings[key] = not settings.get(key, True)
                                        if key == "music_enabled":
                                            update_menu_music()
                                    break
                    elif start_btn.collidepoint(event.pos):
                        create_new_world()
                    elif load_btn.collidepoint(event.pos):
                        load_game()
                    elif settings_btn.collidepoint(event.pos):
                        start_menu_settings_open = True
                    elif export_btn.collidepoint(event.pos):
                        export_save_file()
                    elif import_btn.collidepoint(event.pos):
                        import_save_file()
                    elif mode_btn.collidepoint(event.pos):
                        start_menu_mode = "Creative" if start_menu_mode == "Survival" else "Survival"
                        say(f"New worlds will start in {start_menu_mode} mode.", 2.0)
            draw_start_menu()
            pygame.display.flip()
            continue

        if pause_menu_open:
            update_ambient_music(is_daytime_now())
            tick_music_transition(dt)
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    save_game(auto=True)
                    running = False
                elif event.type == pygame.KEYDOWN:
                    if event.key in (pygame.K_x, pygame.K_F1):
                        close_pause_menu()
                    elif event.key == pygame.K_F5:
                        save_game(auto=False)
                    elif event.key == pygame.K_F9:
                        load_game()
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    lay = get_pause_menu_layout()
                    pos = event.pos
                    if lay["resume"].collidepoint(pos) or _pause_close_rect.collidepoint(pos):
                        close_pause_menu()
                    elif lay["save"].collidepoint(pos):
                        save_game(auto=False)
                    elif lay["load"].collidepoint(pos):
                        load_game()
                    elif lay["new"].collidepoint(pos):
                        create_new_world()
                    elif lay["music_vol"].collidepoint(pos):
                        vols = [0.20, 0.42, 0.65, 0.85, 1.0]
                        cur_v = float(settings.get("music_volume", 0.42))
                        settings["music_volume"] = next((v for v in vols if v > cur_v + 0.02), vols[0])
                        update_ambient_music(is_daytime_now())
                        say(f"Music volume set to {int(round(settings['music_volume'] * 100))}%.")
                    elif lay["interval"].collidepoint(pos):
                        intervals = [30.0, 45.0, 60.0, 120.0]
                        cur_i = intervals.index(settings["auto_save_interval"]) if settings["auto_save_interval"] in intervals else 1
                        settings["auto_save_interval"] = intervals[(cur_i + 1) % len(intervals)]
                        say(f"Auto-save interval set to {int(settings['auto_save_interval'])}s.")
                    elif lay["quit"].collidepoint(pos):
                        save_game(auto=True)
                        running = False
                    else:
                        for s_key, _, t_rect in lay["toggles"]:
                            if t_rect.collidepoint(pos):
                                settings[s_key] = not settings[s_key]
                                if s_key == "music_enabled":
                                    update_ambient_music(is_daytime_now())
                                if s_key == "hardcore" and settings[s_key]:
                                    say("Hardcore enabled: death ends this world. Toggle off before starting if unsure.", 4.5)
                                else:
                                    say(f"{s_key.replace('_', ' ').title()}: {'ON' if settings[s_key] else 'OFF'}")
                                break
            draw_world()
            draw_hud()
            draw_minimap()
            draw_pause_menu()
            pygame.display.flip()
            continue

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                save_game(auto=True)
                running = False
            elif event.type == pygame.KEYDOWN:
                if interior_state is not None:
                    if event.key in (pygame.K_x, pygame.K_F1):
                        exit_structure_interior()
                    elif event.key == pygame.K_e:
                        if _interior_player_near(10.0, 5.0, 2.2):
                            claim_structure_loot()
                        elif interior_state["player_y"] >= 7.5:
                            exit_structure_interior()
                        else:
                            say("Explore the room, or approach the chest/door.", 1.5)
                    continue
                if journal_open:
                    if event.key == pygame.K_F1 or (event.key == pygame.K_x and (event.mod & pygame.KMOD_CTRL)):
                        journal_open = False
                    elif event.key == pygame.K_BACKSPACE:
                        if journal_cursor > 0:
                            journal_text = journal_text[:journal_cursor - 1] + journal_text[journal_cursor:]
                            journal_cursor -= 1
                    elif event.key == pygame.K_DELETE:
                        if journal_cursor < len(journal_text):
                            journal_text = journal_text[:journal_cursor] + journal_text[journal_cursor + 1:]
                    elif event.key == pygame.K_LEFT:
                        journal_cursor = max(0, journal_cursor - 1)
                    elif event.key == pygame.K_RIGHT:
                        journal_cursor = min(len(journal_text), journal_cursor + 1)
                    elif event.key == pygame.K_HOME:
                        journal_cursor = journal_text.rfind("\n", 0, journal_cursor) + 1
                    elif event.key == pygame.K_END:
                        nxt = journal_text.find("\n", journal_cursor)
                        journal_cursor = len(journal_text) if nxt < 0 else nxt
                    elif event.key == pygame.K_PAGEUP:
                        journal_scroll = min(500, journal_scroll + 10)
                    elif event.key == pygame.K_PAGEDOWN:
                        journal_scroll = max(0, journal_scroll - 10)
                    elif event.key == pygame.K_RETURN:
                        if len(journal_text) < 12000:
                            journal_text = journal_text[:journal_cursor] + "\n" + journal_text[journal_cursor:]
                            journal_cursor += 1
                    elif event.unicode and event.unicode.isprintable() and len(journal_text) < 12000:
                        journal_text = journal_text[:journal_cursor] + event.unicode + journal_text[journal_cursor:]
                        journal_cursor += len(event.unicode)
                    continue
                if inventory_open and creative_mode and creative_cat_search_active:
                    if event.key == pygame.K_F1:
                        creative_cat_search_active = False
                        continue
                    if event.key == pygame.K_BACKSPACE:
                        creative_cat_search = creative_cat_search[:-1]
                        creative_cat_ui_page = 0
                        continue
                    if event.key == pygame.K_RETURN:
                        creative_cat_search_active = False
                        continue
                    if event.unicode and event.unicode.isprintable() and len(creative_cat_search) < 20:
                        creative_cat_search += event.unicode
                        creative_cat_ui_page = 0
                        continue
                if interior_state is not None and not inventory_open:
                    if event.key == pygame.K_r:
                        repair_house()
                    elif event.key == pygame.K_u:
                        expand_house()
                    elif event.key == pygame.K_h:
                        remodel_house()
                    elif event.key == pygame.K_e and interior_state["player_y"] >= interior_state.get("room_h", 9) - 1.6:
                        exit_structure_interior()
                    elif event.key == pygame.K_F1:
                        exit_structure_interior()
                    continue
                if event.key == pygame.K_ESCAPE:
                    if not (journal_open or full_map_open or inventory_open or furnace_open):
                        open_pause_menu()
                elif event.key == pygame.K_x and not game_over:
                    if full_map_open:
                        close_fullscreen_map()
                    elif inventory_open or furnace_open:
                        close_ui()
                    elif pause_menu_open:
                        close_pause_menu()
                elif event.key == pygame.K_F1 and not game_over:
                    if full_map_open:
                        close_fullscreen_map()
                    elif inventory_open or furnace_open:
                        close_ui()
                    elif pause_menu_open:
                        close_pause_menu()
                elif full_map_open:
                    if event.key == pygame.K_m:
                        close_fullscreen_map()
                    elif event.key in (pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS):
                        full_map_zoom = min(10.0, full_map_zoom + 1.0)
                    elif event.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                        full_map_zoom = max(3.0, full_map_zoom - 1.0)
                elif event.key == pygame.K_j and not inventory_open and not furnace_open and not game_over and not full_map_open:
                    journal_open = not journal_open
                elif event.key == pygame.K_m and not inventory_open and not furnace_open and not game_over and not journal_open:
                    open_fullscreen_map()
                elif event.key == pygame.K_e and not game_over:
                    nearby_facade = next((f for f in generated_facades
                        if in_bounds(int(f.get("door_x", -1)), int(f.get("door_y", -1)))
                        and tree_layer[int(f["door_y"])][int(f["door_x"])] in (DOOR_CLOSED, DOOR_OPEN)
                        and math.hypot(player.centerx / TILE - float(f.get("door_x", -999)),
                                       player.centery / TILE - float(f.get("door_y", -999))) <= 2.7), None)
                    if nearby_facade is not None and not inventory_open and not furnace_open:
                        enter_structure_interior(nearby_facade)
                    elif journal_open:
                        journal_open = False
                    elif inventory_open or furnace_open:
                        close_ui()
                    else:
                        open_inventory_ui()
                elif inventory_open and settings.get("show_recipes", True) and event.key in (pygame.K_PAGEUP, pygame.K_LEFTBRACKET):
                    recipe_book_page = max(0, recipe_book_page - 1)
                elif open_chest_pos is not None and block_at(open_chest_pos[0], open_chest_pos[1]) == TOMBSTONE and event.key == pygame.K_PAGEUP:
                    tombstone_page = max(0, tombstone_page - 1)
                elif open_chest_pos is not None and block_at(open_chest_pos[0], open_chest_pos[1]) == TOMBSTONE and event.key == pygame.K_PAGEDOWN:
                    tombstone_page = min(1, tombstone_page + 1)
                elif inventory_open and settings.get("show_recipes", True) and event.key in (pygame.K_PAGEDOWN, pygame.K_RIGHTBRACKET):
                    recipe_book_page += 1
                elif event.key == pygame.K_t and not game_over and not inventory_open and not furnace_open:
                    toggle_offhand_torch()
                elif event.key == pygame.K_r and game_over:
                    respawn_player()
                elif event.key == pygame.K_F5:
                    save_game(auto=False)
                elif event.key == pygame.K_F6:
                    export_save_file()
                elif event.key == pygame.K_F7:
                    import_save_file()
                elif event.key == pygame.K_F3 and not inventory_open and not furnace_open:
                    toggle_creative_mode()
                elif event.key == pygame.K_F4 and creative_mode and not inventory_open and not furnace_open:
                    set_creative_hotbar_page(creative_catalog_page + 1)
                elif event.key == pygame.K_F8:
                    auto_jump_enabled = not auto_jump_enabled
                    say(f"Auto-jump {'ON' if auto_jump_enabled else 'OFF'}")
                elif event.key == pygame.K_F9:
                    load_game()
                elif not inventory_open and not furnace_open and not game_over and not journal_open:
                    if pygame.K_1 <= event.key <= pygame.K_8:
                        set_selected_slot(event.key - pygame.K_1)
                    elif event.key in (pygame.K_SPACE, pygame.K_w, pygame.K_UP):
                        do_jump()
                    elif event.key == pygame.K_c:
                        craft_pickaxe_shortcut()
                    elif event.key == pygame.K_f:
                        eat_selected_food()
            elif event.type == pygame.MOUSEWHEEL and not furnace_open and not game_over:
                if inventory_open and creative_mode:
                    creative_cat_ui_page = max(0, creative_cat_ui_page + (1 if event.y < 0 else -1))
                elif inventory_open and settings.get("show_recipes", True):
                    recipe_book_page = max(0, recipe_book_page + (1 if event.y < 0 else -1))
                elif not inventory_open and full_map_open:
                    full_map_zoom = max(3.0, min(10.0, full_map_zoom + (1.0 if event.y > 0 else -1.0)))
                elif not inventory_open:
                    set_selected_slot((selected_slot - event.y) % HOTBAR_SLOTS)
            elif event.type == pygame.MOUSEBUTTONDOWN:
                mx, my = event.pos
                if interior_state is not None and not inventory_open:
                    if event.button == 1 and _interior_close_rect.collidepoint(mx, my):
                        exit_structure_interior()
                    elif event.button == 1 and _interior_chest_rect.collidepoint(mx, my):
                        claim_structure_loot()
                    elif event.button == 1 and _interior_exit_rect.collidepoint(mx, my) and interior_state["player_y"] >= 7.5:
                        exit_structure_interior()
                    continue
                if journal_open:
                    if event.button == 1 and _journal_close_rect.collidepoint(mx, my):
                        journal_open = False
                    continue
                if game_over and event.button == 1:
                    if _death_save_rect.collidepoint(mx, my):
                        save_game(auto=False); say("World saved.", 2.0)
                    elif _death_respawn_rect.collidepoint(mx, my):
                        respawn_player()
                    continue
                if full_map_open:
                    continue
                slot_rects_hud, inv_btn_rect_hud, *_ = get_hud_hotbar_rects()
                if event.button == 1 and not game_over and not inventory_open and not furnace_open and _journal_button_rect.collidepoint(mx, my):
                    journal_open = not journal_open
                    continue
                if event.button == 1 and not game_over and inv_btn_rect_hud.collidepoint(mx, my):
                    if inventory_open or furnace_open:
                        close_ui()
                    else:
                        open_inventory_ui()
                    continue
                if not inventory_open and not furnace_open and not game_over and not full_map_open and not journal_open:
                    clicked_hotbar = False
                    for hot_i, hot_rect in enumerate(slot_rects_hud):
                        if hot_rect.collidepoint(mx, my):
                            set_selected_slot(hot_i)
                            clicked_hotbar = True
                            break
                    if clicked_hotbar:
                        continue
                if inventory_open or furnace_open:
                    lay = get_ui_layout()
                    if event.button == 1 and pygame.Rect(lay["panel"].right - 34, lay["panel"].y + 8, 24, 24).collidepoint(mx, my):
                        close_ui()
                        continue
                    if inventory_open and creative_mode and lay.get("creative_rect") is not None and event.button in (1, 3):
                        if _handle_creative_catalogue_click(lay["creative_rect"], (mx, my), event.button):
                            continue
                    if event.button == 1 and inventory_open and not creative_mode and settings.get("show_recipes", True):
                        recipe_rect = lay.get("recipe_rect")
                        if recipe_rect is not None and _handle_recipe_book_click(recipe_rect, (mx, my)):
                            continue
                    if event.button == 1 and lay["tab_main"].collidepoint(mx, my):
                        globals()["inv_active_tab"] = "main"
                        continue
                    if event.button == 1 and lay["tab_eq"].collidepoint(mx, my):
                        globals()["inv_active_tab"] = "equipped"
                        continue

                    hit_slot = None
                    for rect, c_name, s_idx in get_ui_hitboxes():
                        if rect.collidepoint(mx, my):
                            hit_slot = (c_name, s_idx)
                            break

                    if hit_slot is not None:
                        c_name, s_idx = hit_slot
                        shift_held = bool(pygame.key.get_mods() & pygame.KMOD_SHIFT)
                        if event.button == 1 and shift_held:
                            shift_quick_move(c_name, s_idx)
                            continue
                        if event.button == 1:
                            now_t = pygame.time.get_ticks() / 1000.0
                            is_double = (now_t - last_click_time) <= 0.32 and last_click_slot == (c_name, s_idx)
                            last_click_time = now_t
                            last_click_slot = (c_name, s_idx)
                            if is_double and consolidate_matching_stacks(c_name, s_idx):
                                continue
                            if c_name == "craft_output":
                                handle_output_slot_click()
                                continue
                            if drag_stack is not None and drag_stack[1] > 0:
                                drag_start_pos = (mx, my)
                                drag_moved = False
                                drag_visited_slots = []
                                craft_auto_divided_slots = set()
                            else:
                                sl = _get_slot_value(c_name, s_idx)
                                if sl is not None and sl[1] > 0:
                                    drag_stack = [sl[0], sl[1]]
                                    drag_source = (c_name, s_idx)
                                    item_hold_started = pygame.time.get_ticks() / 1000.0
                                    item_hold_slot = (c_name, s_idx)
                                    drag_start_pos = (mx, my)
                                    drag_moved = False
                                    drag_visited_slots = []
                                    craft_auto_divided_slots = set()
                                    _set_slot_value(c_name, s_idx, None)
                                    if c_name == "craft":
                                        update_craft_output()
                                    sync_dicts_from_ui_slots()
                        elif event.button == 3:
                            if c_name == "craft_output":
                                handle_output_slot_click()
                                continue
                            if drag_stack is not None and drag_stack[1] > 0:
                                if _can_accept_drag_item(c_name, s_idx, drag_stack[0]):
                                    existing = _get_slot_value(c_name, s_idx)
                                    _set_slot_value(c_name, s_idx, [drag_stack[0], 1] if existing is None else [existing[0], existing[1] + 1])
                                    drag_stack[1] -= 1
                                    if drag_stack[1] <= 0:
                                        drag_stack = None
                                        drag_source = None
                                    if c_name == "craft":
                                        update_craft_output()
                                    sync_dicts_from_ui_slots()
                            else:
                                sl = _get_slot_value(c_name, s_idx)
                                if sl is not None and sl[1] > 0:
                                    half = (sl[1] + 1) // 2
                                    rem = sl[1] - half
                                    drag_stack = [sl[0], half]
                                    drag_source = (c_name, s_idx)
                                    _set_slot_value(c_name, s_idx, [sl[0], rem] if rem > 0 else None)
                                    if c_name == "craft":
                                        update_craft_output()
                                    sync_dicts_from_ui_slots()
                    else:
                        if drag_stack is not None and drag_stack[1] > 0:
                            return_drag_stack_to_origin()
                elif not game_over and not journal_open:
                    if event.button == 1:
                        wx, wy = screen_to_world(mx, my)
                        if HOTBAR[selected_slot] == "snowball":
                            throw_snowball(wx, wy)
                        elif HOTBAR[selected_slot] == "bow" or (HOTBAR[selected_slot] is None and get_equipped_gear_by_kind("bow") == "bow"):
                            try_shoot_bow(wx, wy)
                        elif not hit_entity_at(wx, wy):
                            tx, ty = target_tile()
                            mine_block(tx, ty, dt)
                    elif event.button == 3:
                        if HOTBAR[selected_slot] == "snowball":
                            throw_snowball(*screen_to_world(mx, my))
                        elif not eat_selected_food(silent_if_full=True):
                            tx, ty = target_tile()
                            handle_right_click(tx, ty)
            elif event.type == pygame.MOUSEMOTION and (inventory_open or furnace_open):
                mx, my = event.pos
                if drag_stack is not None and drag_stack[1] > 0 and drag_start_pos is not None:
                    if math.hypot(mx - drag_start_pos[0], my - drag_start_pos[1]) > 5:
                        drag_moved = True
                if drag_moved:
                    auto_divide_on_craft_hover(mx, my)
                    record_drag_slot_at(mx, my)
            elif event.type == pygame.MOUSEBUTTONUP and (inventory_open or furnace_open):
                mx, my = event.pos
                if event.button == 1 and drag_stack is not None and drag_stack[1] > 0:
                    target_box = None
                    for rect, c_name, s_idx in get_ui_hitboxes():
                        if rect.collidepoint(mx, my):
                            target_box = (c_name, s_idx)
                            break
                    if drag_moved:
                        if drag_visited_slots:
                            distribute_drag_stack_evenly(fallback_target=target_box)
                        elif target_box is not None:
                            drop_stack_onto_slot(target_box[0], target_box[1])
                        else:
                            return_drag_stack_to_origin()
                    elif target_box is not None:
                        drop_stack_onto_slot(target_box[0], target_box[1])
                    else:
                        return_drag_stack_to_origin()
                drag_start_pos = None
                drag_moved = False
                item_hold_started = None
                item_hold_slot = None
                drag_visited_slots = []
                craft_auto_divided_slots = set()

        if interior_state is not None:
            update_structure_interior(dt)
            draw_structure_interior()
            if inventory_open or furnace_open:
                draw_inventory_screen()
            pygame.display.flip()
            continue

        if (inventory_open or furnace_open) and item_hold_started is not None and drag_stack is not None:
            if pygame.mouse.get_pressed()[0] and pygame.time.get_ticks() / 1000.0 - item_hold_started >= 1.0:
                if drag_stack[1] > 0:
                    spawn_dropped_item(drag_stack[0], 1)
                    drag_stack[1] -= 1
                    play_sound("item_drop")
                    say(f"Dropped 1 {item_label(drag_stack[0])}.")
                    if drag_stack[1] <= 0:
                        drag_stack = None
                        drag_source = None
                item_hold_started = None

        update_dropped_items(dt)

        if full_map_open:
            keys_m = pygame.key.get_pressed()
            pan_spd = 28.0 * dt
            if keys_m[pygame.K_a] or keys_m[pygame.K_LEFT]:
                full_map_pan_x = max(0.0, full_map_pan_x - pan_spd)
            if keys_m[pygame.K_d] or keys_m[pygame.K_RIGHT]:
                full_map_pan_x = min(float(WORLD_W), full_map_pan_x + pan_spd)
            if keys_m[pygame.K_w] or keys_m[pygame.K_UP]:
                full_map_pan_y = max(0.0, full_map_pan_y - pan_spd)
            if keys_m[pygame.K_s] or keys_m[pygame.K_DOWN]:
                full_map_pan_y = min(float(WORLD_H), full_map_pan_y + pan_spd)
            draw_world()
            draw_snowball_projectiles()
            draw_hud()
            draw_fullscreen_map()
            draw_discovery_journal()
            pygame.display.flip()
            continue

        if not inventory_open and not furnace_open and not game_over and not journal_open:
            move_player(dt)
            update_exploration_visibility()
            if pygame.mouse.get_pressed()[0]:
                mx, my = pygame.mouse.get_pos()
                wx, wy = screen_to_world(mx, my)
                if HOTBAR[selected_slot] == "snowball":
                    throw_snowball(wx, wy)
                elif HOTBAR[selected_slot] == "bow":
                    try_shoot_bow(wx, wy)
                elif not hit_entity_at(wx, wy):
                    tx, ty = target_tile()
                    mine_block(tx, ty, dt)
            else:
                mining_target, mining_progress = None, 0.0
        else:
            mining_target, mining_progress = None, 0.0

        if not inventory_open and not furnace_open and not game_over and not journal_open:
            update_automatic_doors()
            update_drowning(dt)
            update_animals(dt)
            # The journal is intentionally player-authored (freeform notes),
            # not an automatic discovery tracker.  Older V87 code still called
            # the removed discovery-scanning updater here, causing a NameError.
            update_fish_entities(dt)
            update_hostiles(dt)
            update_snowball_projectiles(dt)
            update_particles(dt)
            update_leaf_decay(dt)
            update_falling_sand(dt)
            update_water_flow(dt)
            update_crops(dt)
            update_tree_regrowth(dt)
            update_furnace(dt)
            update_weather(dt)

            attack_cooldown = max(0.0, attack_cooldown - dt)
            bow_cooldown = max(0.0, bow_cooldown - dt)
            arm_swing_timer = max(0.0, arm_swing_timer - dt)
            if settings.get("day_cycle", True):
                world_time = (world_time + dt / 180.0) % 1.0
            update_ambient_music(is_daytime_now())
            tick_music_transition(dt)

            if settings.get("auto_save", True) and not game_over:
                auto_save_timer += dt
                if auto_save_timer >= float(settings.get("auto_save_interval", 45.0)):
                    save_game(auto=True)

            if not game_over and not creative_mode:
                last_hunger_tick += dt
                if last_hunger_tick >= 18.0:
                    last_hunger_tick = 0.0
                    hunger = max(0.0, hunger - 0.5)
                if hunger <= 0.0:
                    starvation_timer += dt
                    if starvation_timer >= STARVATION_GRACE_SECONDS:
                        starvation_damage_tick += dt
                        if starvation_damage_tick >= 2.0:
                            starvation_damage_tick = 0.0
                            apply_player_damage(2.0, "Starving!")
                else:
                    starvation_timer = 0.0
                    starvation_damage_tick = 0.0

        # Camera tracks the player using the actual world-space viewport size
        # after zoom, rather than centering a full-size scene and cropping it.
        view_w = SCREEN_W / GAMEPLAY_ZOOM
        view_h = SCREEN_H / GAMEPLAY_ZOOM
        target_cam_x = max(0.0, min(float(WORLD_W * TILE) - view_w, player.centerx - view_w / 2))
        target_cam_y = max(0.0, min(float(WORLD_H * TILE) - view_h, player.centery - view_h / 2))
        cam_lerp = 1.0 - math.exp(-14.0 * dt)
        camera_x += (target_cam_x - camera_x) * cam_lerp
        camera_y += (target_cam_y - camera_y) * cam_lerp

        _minimap_refresh_timer += dt
        if _minimap_refresh_timer >= 0.45:
            _minimap_refresh_timer = 0.0
            _rebuild_minimap_surface()

        # Render only the zoom-adjusted world viewport, then scale it to the
        # display. UI remains at native resolution and mouse picking uses the
        # matching screen_to_world() inverse transform.
        scene_w = max(1, int(round(view_w)))
        scene_h = max(1, int(round(view_h)))
        display_surface = screen
        scene_surface = pygame.Surface((scene_w, scene_h)).convert()
        screen = scene_surface
        draw_world()
        draw_snowball_projectiles()
        screen = display_surface
        zoomed_scene = pygame.transform.scale(scene_surface, (SCREEN_W, SCREEN_H))
        screen.blit(zoomed_scene, (0, 0))

        draw_hud()
        draw_minimap()
        draw_discovery_journal()
        if inventory_open or furnace_open:
            draw_inventory_screen()
            _, _hud_inv_btn, *_ = get_hud_hotbar_rects()
            _draw_hud_inventory_button(_hud_inv_btn)
        pygame.display.flip()

    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    main()