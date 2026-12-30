"""The edits of a finished deep-sky picture for `deepskyproc adjust` (astrocore.adjust)."""
from __future__ import annotations

from astrocore import finish, looks, starlayers
from astrocore.adjust import Adjustable, group

from .config import DEFAULTS, describe_settings

LOOKS = {"natural": "Natural", "hdr": "HDR", "enhanced": "Enhanced", "eye": "As the eye sees it"}
GROUPS = [
    group("brightness", "Brightness",
          ("finish.stretch_level", "Faint parts", "How far the faint parts are lifted out of the sky"),
          ("finish.sky_level", "Sky", "How bright the sky is"),
          ("finish.shadows_mad", "Black point", "How far below the sky black begins: higher shows more of the noise, and "
                                                "no part of the sky turns black")),
    group("colour", "Colour",
          ("finish.saturation", "Colour strength", "How strong the colours are"),
          ("finish.star_colour", "Star colours", "Where the stars' colours come from. By temperature, they are as pale as the eye "
                                                 "sees them; as recorded, as the camera saw them",
           {"true": "By temperature", "measured": "As recorded", "white": "White"}),
          ("finish.star_colour_amount", "Star colour strength", "How much of their colour the stars have: 0 is white"),
          ("finish.star_saturation", "Star saturation", "Stronger or weaker star colours after the stretch")),
    group("contrast", "Local contrast",
          ("finish.enhance_contrast", "Contrast", "How much the structure inside the object stands out"),
          ("finish.enhance_scale_px", "Size", "The size of that structure, in pixels of the full picture"),
          ("finish.enhance_saturation", "Extra colour", "Colour strength on top of the other looks'"),
          looks=("enhanced",)),
    group("faint", "Faint detail",
          ("finish.stretch_method", "Curve", "How brightness is turned into the picture's. Natural keeps the sky dark while the "
                                             "faint parts are lifted; arcsinh leaves every pixel's colour as it is",
           {"natural": "Natural", "ghs": "Hyperbolic", "arcsinh": "Arcsinh"}),
          ("finish.ghs_b", "Shape", "Higher puts more of the contrast close to the sky's brightness, where the faintest parts "
                                    "are, and leaves less for the bright ones"),
          ("finish.ghs_hp", "Highlights from", "From this brightness on, contrast stays as it is: lower keeps more detail in bright "
                                               "cores and stars"),
          text="Choose Hyperbolic, set the sky's brightness above, then raise Shape until the faint parts show.", recipe=True),
    group("cores", "Bright cores",
          ("finish.hdr_method", "Method", "Glow takes the core's own glow down before the stretch; Midtones darkens bright places after "
                                          "it, and shows more of the fine detail inside a core",
           {"log": "Glow", "midtones": "Midtones"}),
          ("finish.hdr_strength", "Strength", "How far bright cores are brought down"),
          ("finish.hdr_scale", "Size", "What counts as glow, as a share of the picture's width: what is smaller keeps its contrast"),
          looks=("hdr", "enhanced"), recipe=True),
    group("apart", "Nebula and stars apart",
          ("finish.apart", "Apart", "Stretches the stars by themselves and lays them back over the nebula. Every other slider is then "
                                    "about the nebula, and these are about the stars"),
          ("finish.apart_stretch", "Stars' glow", "How far the stars' faint glow is lifted: lower keeps them small while the nebula is "
                                                  "lifted out of the sky"),
          ("finish.apart_brightness", "Stars' brightness", "How bright the stars are; 0 takes them out"),
          ("finish.apart_colour", "Stars' colour", "How strong the stars' colours are"),
          text="Switch it on, then raise Faint parts for the nebula. The stars stay as they are.", recipe=True),
    group("small_stars", "Smaller stars",
          ("finish.star_reduction", "Amount", "How much smaller the stars are; what lies between them stays as it is"),
          recipe=True),
]


def _slow(fs: dict) -> set[str]:
    """StarNet takes its time over a picture; the classic method doesn't."""
    if starlayers.mode_of(fs.get("star_layers")) != "classic" and starlayers.find_starnet(fs, None):
        return {"finish.apart"}
    return set()


def tool() -> Adjustable:
    return Adjustable(LOOKS, GROUPS, describe_settings(), looks.Redraw, finish.resolve_options, DEFAULTS["finish"], _slow)
