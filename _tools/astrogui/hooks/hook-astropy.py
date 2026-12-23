"""PyInstaller hook for astropy, used instead of the one in pyinstaller-hooks-contrib (#945).

The window uses astropy only to open FITS files (`astropy.io.fits`, in astrogui/core/fileview.py). The
community hook imports every astropy package to list its modules, and bundles all of them: that printed
warnings about packages the window never uses, and added astropy's own tests to the program. This one
does the same without the packages in LEAVE_OUT and the tests.

PyInstaller finds it through `hookspath` in astrogui.spec. How to look after it: DEVELOPING.md, *The astropy hook*.
"""
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

# packages the window doesn't use and that warn when PyInstaller imports them
LEAVE_OUT = ["astropy.samp",              # warns that it is deprecated since astropy 8.0
             "astropy.visualization"]     # its wcsaxes needs matplotlib, which the window doesn't install


def wanted(name: str) -> bool:
    """Whether an astropy module goes into the program. (One that another module imports goes in anyway.)"""
    return "tests" not in name.split(".") and not any(name == p or name.startswith(p + ".") for p in LEAVE_OUT)


# the rest is what the community hook collects
hiddenimports = collect_submodules("astropy", filter=wanted)
hiddenimports += ["numpy.lib.recfunctions"]           # imported by astropy's compiled code, where PyInstaller can't see it
datas = collect_data_files("astropy", excludes=["**/tests"] + [p.split(".", 1)[1].replace(".", "/")
                                                               for p in LEAVE_OUT])
# the tables of the unit and coordinate parsers are read as files, not imported
datas += [(src, dest) for src, dest in collect_data_files("astropy", include_py_files=True)
          if src.endswith(("_parsetab.py", "_lextab.py"))]
datas += copy_metadata("astropy") + copy_metadata("numpy")      # astropy asks for its and numpy's versions
