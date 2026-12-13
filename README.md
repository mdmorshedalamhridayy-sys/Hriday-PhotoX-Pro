# Hriday PhotoX Pro

Branded Hriday PhotoX Pro advanced photo editor prototype with the official app logo in the header and Windows application icon.

Single-file advanced photo editor prototype with editable layer stack, per-layer adjustments, masks, RAW import (optional rawpy), 3D .cube LUT support, color grading and .hpx project save/load.

## Install
Recommended for legacy Windows target: Python 3.8 (64-bit), then:
```bat
py -3.8 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python hriday_photox_pro.py
```

RAW support is optional. If the rawpy wheel is unavailable for your platform, install a compatible rawpy build separately or omit it; the app will still open standard image formats.

## Build EXE (run on Windows)
```bat
py -3.8 -m PyInstaller --noconfirm --clean --windowed --name "Hriday PhotoX Pro" --icon "assets\logo.ico" --add-data "assets;assets" --collect-all PyQt5 hriday_photox_pro.py
```
EXE appears under `dist\Hriday PhotoX Pro\`.

## GitHub
```bat
git init
git add .
git commit -m "Hriday PhotoX Pro initial"
git branch -M main
git remote add origin https://github.com/YOUR-USERNAME/Hriday-PhotoX-Pro.git
git push -u origin main
```

## Current implementation / limitations
- Editable layer stack stores original layer images, per-layer develop settings, opacity, visibility, blend mode and grayscale mask.
- Mask painting is available on the canvas; black hides, white reveals.
- Supports 3D `.cube` LUT import with trilinear interpolation.
- RAW import uses rawpy if installed and converts the RAW to a rendered RGB layer. It is not a full RAW parametric pipeline and does not preserve the camera RAW mosaic.
- Project `.hpx` stores embedded layer pixels and masks. LUT files are external and must be reloaded after reopening a project.
- This is an advanced starter/prototype, not yet a complete Photoshop/Lightroom replacement. Selection tools, curves UI, clone/heal, vector/text layers, undo history, GPU acceleration, ICC color management, PSD/PSB, full RAW controls and extensive format validation remain future work.
- Windows 7 support is legacy and must be tested on an actual Windows 7 system. Python 3.8 and the pinned dependency versions are end-of-life/legacy choices, not recommended for internet-facing software.


## Brand assets
- `assets/logo.png`: app header logo (transparent PNG).
- `assets/logo.ico`: Windows executable and window icon.
- The application loads these assets from the project folder or the PyInstaller bundle.

## GitHub Actions build
The workflow at `.github/workflows/windows-build.yml` builds the Windows app on pushes to `main` or when manually started from the Actions tab. Download the `Hriday-PhotoX-Pro-Windows` artifact after a successful run.
