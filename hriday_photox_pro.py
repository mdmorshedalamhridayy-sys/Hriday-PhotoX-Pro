# Hriday PhotoX Pro - single-file professional photo editor starter
# Python 3.8+, PyQt5, Pillow, NumPy. Optional RAW: rawpy.
# Project format .hpx stores original layer pixels, masks and settings (non-destructive).

import sys, os, json, base64, io, copy
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps, ImageDraw

from PyQt5.QtCore import Qt, QPoint
from PyQt5.QtGui import QImage, QPixmap, QPainter, QPen, QColor, QIcon
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QLabel, QPushButton, QFileDialog,
    QVBoxLayout, QHBoxLayout, QGridLayout, QSlider, QListWidget, QListWidgetItem,
    QMessageBox, QSplitter, QGroupBox, QComboBox, QInputDialog, QCheckBox,
    QDoubleSpinBox, QSpinBox, QTabWidget, QToolBar, QAction, QStatusBar
)

APP = "Hriday PhotoX Pro"
VERSION = "0.2.0"

def resource_path(relative_path):
    """Resolve bundled assets in development and PyInstaller builds."""
    base = getattr(sys, "_MEIPASS", str(Path(__file__).resolve().parent))
    return str(Path(base) / relative_path)

LOGO_PNG = resource_path("assets/logo.png")
LOGO_ICO = resource_path("assets/logo.ico")

STYLE = """
QWidget { background:#101426; color:#e8eaff; font-family:Segoe UI; font-size:10pt; }
QMainWindow { background:#0b1020; }
QPushButton { background:#242d4d; border:1px solid #46517b; border-radius:6px; padding:7px 10px; }
QPushButton:hover { background:#5942a8; border-color:#9b83ff; }
QListWidget,QComboBox,QSpinBox,QDoubleSpinBox { background:#171e35; border:1px solid #354064; border-radius:5px; padding:5px; }
QSlider::groove:horizontal { height:6px; background:#303958; border-radius:3px; }
QSlider::handle:horizontal { background:#9b83ff; width:14px; margin:-5px 0; border-radius:7px; }
QGroupBox { border:1px solid #354064; border-radius:7px; margin-top:9px; padding:8px; font-weight:bold; }
QGroupBox::title { subcontrol-origin:margin; left:9px; padding:0 4px; }
QTabBar::tab { background:#171e35; padding:8px 12px; }
QTabBar::tab:selected { background:#5942a8; }
"""

def pil_to_qpixmap(img):
    img = img.convert("RGBA")
    raw = img.tobytes("raw", "RGBA")
    qimg = QImage(raw, img.width, img.height, QImage.Format_RGBA8888).copy()
    return QPixmap.fromImage(qimg)

def image_to_b64(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")

def b64_to_image(value, mode=None):
    im = Image.open(io.BytesIO(base64.b64decode(value)))
    return im.convert(mode) if mode else im.copy()

def parse_cube(path):
    """Read a .cube 3D LUT. Returns (size, float32 RGB LUT array)."""
    size = None
    values = []
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            key = parts[0].upper()
            if key in ("TITLE", "DOMAIN_MIN", "DOMAIN_MAX"):
                continue
            if key == "LUT_3D_SIZE":
                size = int(parts[1])
                continue
            try:
                if len(parts) >= 3:
                    values.append([float(parts[0]), float(parts[1]), float(parts[2])])
            except ValueError:
                pass
    if not size or len(values) != size ** 3:
        raise ValueError("Invalid .cube file: LUT_3D_SIZE/data count mismatch")
    # .cube ordering: red changes fastest; reshape as [B,G,R,RGB], then transpose.
    lut = np.asarray(values, dtype=np.float32).reshape((size, size, size, 3))
    lut = np.transpose(lut, (2, 1, 0, 3))
    return size, lut

def apply_cube(img, lut_data):
    size, lut = lut_data
    arr = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    coords = np.clip(arr, 0, 1) * (size - 1)
    lo = np.floor(coords).astype(np.int32)
    hi = np.minimum(lo + 1, size - 1)
    frac = coords - lo
    out = np.zeros_like(arr, dtype=np.float32)
    # Trilinear interpolation, channel order RGB.
    for ri in (0, 1):
        for gi in (0, 1):
            for bi in (0, 1):
                rr = hi[..., 0] if ri else lo[..., 0]
                gg = hi[..., 1] if gi else lo[..., 1]
                bb = hi[..., 2] if bi else lo[..., 2]
                wr = frac[..., 0] if ri else (1-frac[..., 0])
                wg = frac[..., 1] if gi else (1-frac[..., 1])
                wb = frac[..., 2] if bi else (1-frac[..., 2])
                out += lut[rr, gg, bb] * (wr * wg * wb)[..., None]
    return Image.fromarray(np.uint8(np.clip(out, 0, 1) * 255), "RGB")

def grade_image(img, settings, lut=None):
    """Non-destructive per-layer develop settings."""
    im = img.convert("RGB")
    a = np.asarray(im, dtype=np.float32) / 255.0

    exposure = float(settings.get("exposure", 0))
    a *= (2.0 ** exposure)

    contrast = float(settings.get("contrast", 0))
    pivot = 0.18
    a = (a - pivot) * (1.0 + contrast / 100.0) + pivot

    saturation = float(settings.get("saturation", 0))
    lum = (a[..., 0:1] * .2126 + a[..., 1:2] * .7152 + a[..., 2:3] * .0722)
    a = lum + (a - lum) * (1.0 + saturation / 100.0)

    temp = float(settings.get("temperature", 0)) / 100.0
    tint = float(settings.get("tint", 0)) / 100.0
    a[..., 0] += temp * .12 + tint * .025
    a[..., 2] -= temp * .12
    a[..., 1] += tint * .10

    # Lift / gamma / gain controls.
    lift = float(settings.get("lift", 0)) / 100.0
    gamma = float(settings.get("gamma", 0)) / 100.0
    gain = float(settings.get("gain", 0)) / 100.0
    a = a + lift * .15
    a = np.power(np.clip(a, 0, 1), max(.1, 1.0 - gamma * .8))
    a *= (1.0 + gain * .5)

    # Highlights/shadows are luminance weighted.
    lum = np.mean(a, axis=2, keepdims=True)
    a += (lum ** 2) * (float(settings.get("highlights", 0)) / 100.0) * .25
    a += ((1-lum) ** 2) * (float(settings.get("shadows", 0)) / 100.0) * .25

    out = Image.fromarray(np.uint8(np.clip(a, 0, 1) * 255), "RGB")
    sharp = float(settings.get("sharpness", 0))
    if sharp:
        out = ImageEnhance.Sharpness(out).enhance(max(0, 1 + sharp / 50.0))
    if lut is not None:
        out = apply_cube(out, lut)
    return out

class PhotoCanvas(QLabel):
    def __init__(self, parent=None):
        super().__init__("Open an image or project to begin")
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(500, 360)
        self.setStyleSheet("QLabel{background:#080c18;border:1px solid #303958;border-radius:8px;color:#7f8bad;}")
        self.pix = None
        self.owner = parent

    def set_image(self, img):
        self.pix = pil_to_qpixmap(img)
        self.refresh()

    def refresh(self):
        if self.pix:
            self.setPixmap(self.pix.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, event):
        self.refresh()
        super().resizeEvent(event)

    def mousePressEvent(self, event):
        if self.owner and self.owner.mask_paint_mode and event.button() == Qt.LeftButton:
            self.owner.paint_mask(event.pos())
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.owner and self.owner.mask_paint_mode and (event.buttons() & Qt.LeftButton):
            self.owner.paint_mask(event.pos())
        super().mouseMoveEvent(event)

class PhotoX(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP + " " + VERSION)
        if os.path.exists(LOGO_ICO):
            self.setWindowIcon(QIcon(LOGO_ICO))
        self.resize(1500, 940)
        self.layers = []
        self.active = -1
        self.canvas = PhotoCanvas(self)
        self.lut = None
        self.lut_name = ""
        self.mask_paint_mode = False
        self.brush_size = 35
        self._build_ui()
        self.statusBar().showMessage("Ready | Open an image, import RAW, or create a project")

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(10, 8, 10, 8)

        top = QHBoxLayout()
        if os.path.exists(LOGO_PNG):
            logo_label = QLabel()
            logo_label.setPixmap(QPixmap(LOGO_PNG).scaled(58, 58, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            logo_label.setToolTip(APP)
            top.addWidget(logo_label)
        brand = QLabel("HRIDAY PHOTOX PRO\nProfessional Photo Editing Studio")
        brand.setStyleSheet("font-size:16pt;font-weight:800;color:#b9a8ff;padding:4px; line-height:1.2;")
        top.addWidget(brand)
        top.addStretch()
        actions = [
            ("Open Image", self.open_image), ("Import RAW", self.open_raw),
            ("Save Project", self.save_project), ("Open Project", self.open_project),
            ("Export", self.export_image)
        ]
        for text, fn in actions:
            b = QPushButton(text); b.clicked.connect(fn); top.addWidget(b)
        root.addLayout(top)

        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)

        left = QWidget(); left.setMinimumWidth(175); left.setMaximumWidth(220)
        ll = QVBoxLayout(left)
        ll.addWidget(self.heading("TOOLS"))
        for text, fn in [
            ("Add Image Layer", self.add_layer),
            ("Add Empty Layer", self.add_empty_layer),
            ("Duplicate Layer", self.duplicate_layer),
            ("Delete Layer", self.delete_layer),
            ("Move Layer Up", lambda: self.move_layer(1)),
            ("Move Layer Down", lambda: self.move_layer(-1)),
            ("Add / Reset Mask", self.add_mask),
            ("Paint Mask: OFF", self.toggle_mask_paint),
            ("Invert Mask", self.invert_mask),
            ("Fill Mask White", lambda: self.fill_mask(255)),
            ("Fill Mask Black", lambda: self.fill_mask(0)),
            ("Load LUT (.cube)", self.load_lut),
            ("Remove LUT", self.remove_lut),
        ]:
            b = QPushButton(text)
            if text.startswith("Paint Mask"):
                self.mask_button = b
            b.clicked.connect(fn); ll.addWidget(b)
        ll.addStretch()
        split.addWidget(left)

        center = QWidget(); cl = QVBoxLayout(center)
        cl.addWidget(self.canvas, 1)
        self.canvas_info = QLabel("Canvas • Fit view • Mask painting: click/drag on canvas when enabled")
        self.canvas_info.setStyleSheet("color:#8c98ba;padding:4px;")
        cl.addWidget(self.canvas_info)
        split.addWidget(center)

        right = QWidget(); right.setMinimumWidth(300); right.setMaximumWidth(370)
        rl = QVBoxLayout(right)
        tabs = QTabWidget()
        layer_tab = QWidget(); lt = QVBoxLayout(layer_tab)
        lt.addWidget(QLabel("LAYER STACK • top layer is composited last"))
        self.layer_list = QListWidget()
        self.layer_list.currentRowChanged.connect(self.select_layer)
        lt.addWidget(self.layer_list, 1)
        row = QHBoxLayout()
        self.visible_check = QCheckBox("Visible"); self.visible_check.setChecked(True)
        self.visible_check.stateChanged.connect(self.set_visibility)
        row.addWidget(self.visible_check)
        row.addWidget(QLabel("Opacity"))
        self.opacity = QSlider(Qt.Horizontal); self.opacity.setRange(0,100); self.opacity.setValue(100)
        self.opacity.valueChanged.connect(self.set_opacity)
        row.addWidget(self.opacity)
        lt.addLayout(row)
        self.blend = QComboBox(); self.blend.addItems(["Normal", "Multiply", "Screen", "Add"])
        self.blend.currentTextChanged.connect(self.set_blend)
        lt.addWidget(QLabel("Blend mode")); lt.addWidget(self.blend)
        tabs.addTab(layer_tab, "Layers")

        develop_tab = QWidget(); dt = QVBoxLayout(develop_tab)
        self.controls = {}
        groups = [
            ("Basic", [("exposure","Exposure",-50,50),("contrast","Contrast",-100,100),
                       ("saturation","Saturation",-100,100),("temperature","Temperature",-100,100),
                       ("tint","Tint",-100,100),("highlights","Highlights",-100,100),
                       ("shadows","Shadows",-100,100)]),
            ("Color Grading", [("lift","Lift",-100,100),("gamma","Gamma",-100,100),
                               ("gain","Gain",-100,100),("sharpness","Sharpness",-100,100)])
        ]
        for group_name, entries in groups:
            box = QGroupBox(group_name); form = QVBoxLayout(box)
            for key, title, lo, hi in entries:
                line = QHBoxLayout()
                lab = QLabel(title); lab.setMinimumWidth(90)
                slider = QSlider(Qt.Horizontal); slider.setRange(lo,hi); slider.setValue(0)
                value = QLabel("0"); value.setFixedWidth(30); value.setAlignment(Qt.AlignRight)
                slider.valueChanged.connect(lambda v,k=key,val=value: self.change_setting(k,v,val))
                line.addWidget(lab); line.addWidget(slider,1); line.addWidget(value)
                form.addLayout(line); self.controls[key] = slider
            dt.addWidget(box)
        reset = QPushButton("Reset Selected Layer Adjustments")
        reset.clicked.connect(self.reset_adjustments); dt.addWidget(reset)
        dt.addStretch()
        tabs.addTab(develop_tab, "Develop")

        mask_tab = QWidget(); mt = QVBoxLayout(mask_tab)
        mt.addWidget(QLabel("MASK PAINTING"))
        mt.addWidget(QLabel("White reveals the layer; black hides it. Paint directly on the canvas."))
        brushrow = QHBoxLayout()
        brushrow.addWidget(QLabel("Brush size"))
        self.brush = QSpinBox(); self.brush.setRange(1,300); self.brush.setValue(35)
        self.brush.valueChanged.connect(lambda v: setattr(self,"brush_size",v))
        brushrow.addWidget(self.brush); mt.addLayout(brushrow)
        self.paint_color = QComboBox(); self.paint_color.addItems(["Black (hide)", "White (reveal)"])
        mt.addWidget(self.paint_color)
        mt.addWidget(QLabel("Mask operations affect the selected layer."))
        tabs.addTab(mask_tab, "Mask")
        rl.addWidget(tabs)
        split.addWidget(right)
        split.setSizes([190, 950, 340])

        toolbar = QToolBar("Quick Actions")
        self.addToolBar(toolbar)
        for label, fn in [("Fit Preview", self.render), ("Reset All", self.reset_all)]:
            act = QAction(label, self); act.triggered.connect(fn); toolbar.addAction(act)

    def heading(self, text):
        x = QLabel(text); x.setStyleSheet("font-size:11pt;font-weight:bold;color:#9b83ff;padding:7px;")
        return x

    def new_layer(self, name, image, kind="pixel"):
        if image is not None:
            image = image.convert("RGBA")
        layer = {"name":name, "image":image, "visible":True, "opacity":100,
                 "blend":"Normal", "mask":None, "settings":{}, "kind":kind}
        self.layers.append(layer)
        self.active = len(self.layers)-1
        self.refresh_layer_list()
        self.render()

    def open_image(self):
        path, _ = QFileDialog.getOpenFileName(self,"Open Image","","Images (*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp)")
        if not path: return
        try:
            im = Image.open(path).convert("RGBA")
            self.layers = []
            self.new_layer(Path(path).name, im)
            self.statusBar().showMessage("Opened " + path)
        except Exception as e:
            QMessageBox.critical(self,"Open error",str(e))

    def open_raw(self):
        path, _ = QFileDialog.getOpenFileName(self,"Import RAW","","RAW Files (*.dng *.nef *.cr2 *.cr3 *.arw *.raf *.rw2 *.orf *.pef *.raw)")
        if not path: return
        try:
            import rawpy
            with rawpy.imread(path) as raw:
                rgb = raw.postprocess(use_camera_wb=True, no_auto_bright=False, output_bps=8)
            im = Image.fromarray(rgb).convert("RGBA")
            self.layers = []
            self.new_layer(Path(path).name + " [RAW develop]", im)
            self.statusBar().showMessage("RAW imported via rawpy: " + path)
        except ImportError:
            QMessageBox.warning(self,"RAW support missing","Install optional RAW support:\npython -m pip install rawpy")
        except Exception as e:
            QMessageBox.critical(self,"RAW import failed",str(e))

    def add_layer(self):
        path, _ = QFileDialog.getOpenFileName(self,"Add Image Layer","","Images (*.png *.jpg *.jpeg *.bmp *.tif *.webp)")
        if path:
            try:
                im = Image.open(path).convert("RGBA")
                if self.layers:
                    base_size = self.document_size()
                    im.thumbnail(base_size)
                self.new_layer(Path(path).name, im)
            except Exception as e: QMessageBox.critical(self,"Layer error",str(e))

    def add_empty_layer(self):
        if not self.layers:
            QMessageBox.information(self,"Empty layer","Open a base image first."); return
        w,h = self.document_size()
        name, ok = QInputDialog.getText(self,"New Layer","Layer name:",text="New Layer")
        if ok and name:
            self.new_layer(name, Image.new("RGBA",(w,h),(0,0,0,0)), "empty")

    def duplicate_layer(self):
        if self.active < 0: return
        src = self.layers[self.active]
        dup = copy.deepcopy(src); dup["name"] += " copy"
        self.layers.insert(self.active+1,dup); self.active += 1
        self.refresh_layer_list(); self.render()

    def delete_layer(self):
        if self.active < 0: return
        self.layers.pop(self.active)
        self.active = min(self.active, len(self.layers)-1)
        self.refresh_layer_list(); self.render()

    def move_layer(self, direction):
        if self.active < 0: return
        new = self.active + direction
        if 0 <= new < len(self.layers):
            self.layers[self.active], self.layers[new] = self.layers[new], self.layers[self.active]
            self.active = new; self.refresh_layer_list(); self.render()

    def refresh_layer_list(self):
        self.layer_list.blockSignals(True); self.layer_list.clear()
        for i, layer in enumerate(self.layers):
            prefix = "◉ " if layer["visible"] else "○ "
            mask = " [MASK]" if layer["mask"] is not None else ""
            item = QListWidgetItem(prefix + layer["name"] + mask)
            self.layer_list.addItem(item)
        if self.active >= 0:
            self.layer_list.setCurrentRow(self.active)
        self.layer_list.blockSignals(False)
        self.sync_controls()

    def select_layer(self, row):
        if row < 0 or row >= len(self.layers): return
        self.active = row; self.sync_controls(); self.render()

    def sync_controls(self):
        if self.active < 0: return
        layer = self.layers[self.active]
        self.visible_check.blockSignals(True); self.visible_check.setChecked(layer["visible"]); self.visible_check.blockSignals(False)
        self.opacity.blockSignals(True); self.opacity.setValue(layer["opacity"]); self.opacity.blockSignals(False)
        self.blend.blockSignals(True); self.blend.setCurrentText(layer["blend"]); self.blend.blockSignals(False)
        for key, slider in self.controls.items():
            slider.blockSignals(True); slider.setValue(int(layer["settings"].get(key,0))); slider.blockSignals(False)

    def set_visibility(self, state):
        if self.active >= 0:
            self.layers[self.active]["visible"] = bool(state); self.refresh_layer_list(); self.render()

    def set_opacity(self, value):
        if self.active >= 0:
            self.layers[self.active]["opacity"] = value; self.render()

    def set_blend(self, value):
        if self.active >= 0:
            self.layers[self.active]["blend"] = value; self.render()

    def change_setting(self, key, value, label):
        label.setText(str(value))
        if self.active >= 0:
            self.layers[self.active]["settings"][key] = value
            self.render()

    def reset_adjustments(self):
        if self.active < 0: return
        self.layers[self.active]["settings"] = {}
        self.sync_controls(); self.render()

    def reset_all(self):
        for layer in self.layers: layer["settings"] = {}
        self.lut = None; self.lut_name = ""
        self.refresh_layer_list(); self.render()

    def document_size(self):
        for layer in self.layers:
            if layer["image"] is not None:
                return layer["image"].size
        return (1200,800)

    def add_mask(self):
        if self.active < 0: return
        w,h = self.document_size()
        self.layers[self.active]["mask"] = Image.new("L",(w,h),255)
        self.refresh_layer_list(); self.render()

    def toggle_mask_paint(self):
        if self.active < 0 or self.layers[self.active]["mask"] is None:
            QMessageBox.information(self,"Mask needed","Select a layer and click Add / Reset Mask first."); return
        self.mask_paint_mode = not self.mask_paint_mode
        self.mask_button.setText("Paint Mask: " + ("ON" if self.mask_paint_mode else "OFF"))
        self.statusBar().showMessage("Mask painting " + ("enabled" if self.mask_paint_mode else "disabled"))

    def fill_mask(self, value):
        if self.active < 0: return
        layer = self.layers[self.active]
        if layer["mask"] is None: self.add_mask()
        layer["mask"] = Image.new("L", self.document_size(), value)
        self.render()

    def invert_mask(self):
        if self.active < 0: return
        layer = self.layers[self.active]
        if layer["mask"] is not None:
            layer["mask"] = ImageOps.invert(layer["mask"]); self.render()

    def paint_mask(self, pos):
        if self.active < 0: return
        layer = self.layers[self.active]
        if layer["mask"] is None: return
        pm = self.canvas.pix
        if pm is None: return
        # Map canvas widget position to fitted pixmap and then to document pixels.
        label_w, label_h = self.canvas.width(), self.canvas.height()
        scale = min(label_w/pm.width(), label_h/pm.height())
        shown_w, shown_h = pm.width()*scale, pm.height()*scale
        off_x, off_y = (label_w-shown_w)/2, (label_h-shown_h)/2
        x = (pos.x()-off_x)/shown_w * layer["mask"].width
        y = (pos.y()-off_y)/shown_h * layer["mask"].height
        if not (0 <= x < layer["mask"].width and 0 <= y < layer["mask"].height): return
        mask = layer["mask"].copy()
        d = ImageDraw.Draw(mask)
        color = 0 if self.paint_color.currentIndex() == 0 else 255
        r = self.brush_size/2.0
        d.ellipse((x-r,y-r,x+r,y+r), fill=color)
        layer["mask"] = mask
        self.render()

    def load_lut(self):
        path, _ = QFileDialog.getOpenFileName(self,"Load 3D LUT","","Cube LUT (*.cube)")
        if not path: return
        try:
            self.lut = parse_cube(path); self.lut_name = Path(path).name
            self.canvas_info.setText("Active LUT: " + self.lut_name + " • Applied at render/export")
            self.render()
        except Exception as e: QMessageBox.critical(self,"LUT error",str(e))

    def remove_lut(self):
        self.lut = None; self.lut_name = ""
        self.canvas_info.setText("LUT removed"); self.render()

    def _blend(self, base, top, mode):
        b = np.asarray(base.convert("RGB"),dtype=np.float32)/255
        t = np.asarray(top.convert("RGB"),dtype=np.float32)/255
        if mode == "Multiply": c = b*t
        elif mode == "Screen": c = 1-(1-b)*(1-t)
        elif mode == "Add": c = np.clip(b+t,0,1)
        else: c = t
        return Image.fromarray(np.uint8(np.clip(c,0,1)*255),"RGB")

    def render_document(self):
        if not self.layers: return None
        w,h = self.document_size()
        comp = Image.new("RGBA",(w,h),(0,0,0,0))
        for layer in self.layers:
            if not layer["visible"] or layer["image"] is None: continue
            im = layer["image"].copy()
            if im.size != (w,h):
                im.thumbnail((w,h))
                canvas = Image.new("RGBA",(w,h),(0,0,0,0))
                canvas.alpha_composite(im,((w-im.width)//2,(h-im.height)//2)); im=canvas
            developed = grade_image(im.convert("RGB"),layer["settings"],self.lut)
            rgba = developed.convert("RGBA")
            alpha = im.getchannel("A")
            mask = layer["mask"]
            if mask is not None:
                if mask.size != (w,h): mask = mask.resize((w,h),Image.Resampling.LANCZOS if hasattr(Image,"Resampling") else Image.LANCZOS)
                alpha = Image.fromarray((np.asarray(alpha,dtype=np.float32)*np.asarray(mask,dtype=np.float32)/255).astype("uint8"))
            alpha = Image.fromarray((np.asarray(alpha,dtype=np.float32)*layer["opacity"]/100).astype("uint8"))
            rgba.putalpha(alpha)
            if layer["blend"] == "Normal":
                comp.alpha_composite(rgba)
            else:
                # Blend modes use source-over alpha, with blend result.
                blended = self._blend(comp.convert("RGB"),rgba.convert("RGB"),layer["blend"])
                mixed = Image.blend(comp.convert("RGB"),blended,layer["opacity"]/100)
                comp = mixed.convert("RGBA")
        return comp

    def render(self):
        comp = self.render_document()
        if comp is not None:
            self.canvas.set_image(comp)
            self.statusBar().showMessage("{} layers • {} × {} px{}".format(len(self.layers),comp.width,comp.height,
                " • LUT: "+self.lut_name if self.lut_name else ""))

    def export_image(self):
        comp = self.render_document()
        if comp is None:
            QMessageBox.information(self,"Export","Open or create an image first."); return
        path, selected = QFileDialog.getSaveFileName(self,"Export Flattened Image","HridayPhotoX.png",
            "PNG (*.png);;JPEG (*.jpg *.jpeg);;TIFF (*.tif *.tiff);;WEBP (*.webp)")
        if not path: return
        try:
            if path.lower().endswith((".jpg",".jpeg")): comp.convert("RGB").save(path,quality=95)
            else: comp.save(path)
            self.statusBar().showMessage("Exported: "+path)
        except Exception as e: QMessageBox.critical(self,"Export error",str(e))

    def save_project(self):
        if not self.layers:
            QMessageBox.information(self,"Save Project","Nothing to save."); return
        path, _ = QFileDialog.getSaveFileName(self,"Save Hriday PhotoX Project","Untitled.hpx","Hriday PhotoX Project (*.hpx)")
        if not path: return
        try:
            data = {"format":"HridayPhotoX","version":1,"layers":[]}
            for layer in self.layers:
                data["layers"].append({
                    "name":layer["name"],"image":image_to_b64(layer["image"]) if layer["image"] else None,
                    "mask":image_to_b64(layer["mask"]) if layer["mask"] else None,
                    "visible":layer["visible"],"opacity":layer["opacity"],"blend":layer["blend"],
                    "settings":layer["settings"],"kind":layer["kind"]
                })
            data["lut_name"] = self.lut_name
            # LUT is kept external by design; project stores its filename for relinking.
            with open(path,"w",encoding="utf-8") as f: json.dump(data,f)
            QMessageBox.information(self,"Project saved","Saved editable project:\n"+path+
                ("\n\nRemember to keep the .cube LUT file available: "+self.lut_name if self.lut_name else ""))
        except Exception as e: QMessageBox.critical(self,"Save error",str(e))

    def open_project(self):
        path, _ = QFileDialog.getOpenFileName(self,"Open Hriday PhotoX Project","","Hriday PhotoX Project (*.hpx)")
        if not path: return
        try:
            with open(path,"r",encoding="utf-8") as f: data=json.load(f)
            if data.get("format") != "HridayPhotoX": raise ValueError("Not a Hriday PhotoX project")
            new_layers=[]
            for d in data["layers"]:
                new_layers.append({
                    "name":d["name"],"image":b64_to_image(d["image"],"RGBA") if d.get("image") else None,
                    "mask":b64_to_image(d["mask"],"L") if d.get("mask") else None,
                    "visible":d.get("visible",True),"opacity":d.get("opacity",100),
                    "blend":d.get("blend","Normal"),"settings":d.get("settings",{}),"kind":d.get("kind","pixel")
                })
            self.layers=new_layers; self.active=len(self.layers)-1
            self.lut=None; self.lut_name=data.get("lut_name","")
            self.refresh_layer_list(); self.render()
            if self.lut_name:
                QMessageBox.information(self,"Relink LUT","Project references LUT '"+self.lut_name+"'. Please load it again using Load LUT (.cube).")
        except Exception as e: QMessageBox.critical(self,"Open project error",str(e))

def main():
    app=QApplication(sys.argv)
    app.setApplicationName(APP)
    if os.path.exists(LOGO_ICO):
        app.setWindowIcon(QIcon(LOGO_ICO))
    app.setStyleSheet(STYLE)
    win=PhotoX(); win.show()
    sys.exit(app.exec_())

if __name__=="__main__":
    main()
