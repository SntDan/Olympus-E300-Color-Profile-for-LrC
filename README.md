# Olympus E-300 Color Profile for Lightroom Classic

> **Disclaimer**
> This is an unofficial, non-commercial personal project and is **not affiliated with, endorsed by, or sponsored by OM Digital Solutions Corporation, Olympus Corporation, or Adobe Inc.** Brand, camera, and software names are used solely to indicate compatibility. The included `.dcp` is constructed independently per the DNG specification; this repository does **not** redistribute any proprietary binary resources extracted from vendor software, third-party camera profiles, or original `.ORF` RAW files.

An unofficial DNG Camera Profile (**`E-300 Standard`**) for **Olympus E-300 (Kodak CCD)** `.ORF` files in Adobe Lightroom Classic / Camera Raw. It approximates the baseline sRGB rendering of OM Workspace (Standard mode, Normal gradation, Contrast 0, Saturation 0) using transforms derived from E-300 MakerNote color matrices and OM Workspace's tone/color behavior rather than per-photo fitting, while keeping normal Lightroom Classic editing controls available.

[中文说明见下方 / Chinese Version Below](#olympus-e-300-lightroom-classic-色彩配置文件)

---

## Installation & Usage

1. Download `E-300 Standard.zip` (or the unpacked `E-300 Standard.dcp`) from [GitHub Releases](https://github.com/SntDan/Olympus-E300-Color-Profile-for-LrC/releases/latest) — or directly from [profiles/E-300 Standard.zip](profiles/E-300%20Standard.zip).
2. Open an Olympus E-300 `.ORF` file in Lightroom Classic (**Develop** module).
3. Open the **Profile Browser** → click **`+` → Import Profiles...** → select `E-300 Standard.zip`.
4. Select **`E-300 Standard`** in the Profile Browser.
5. Baseline settings to match OM Workspace default output: set **White Balance = As Shot**, leave Basic sliders at `0`, and disable Auto Tone. Standard Lightroom Classic adjustments can be applied on top as usual.

---

## Real-World Comparison (vs. OM Workspace sRGB)

- **[Compare OM Workspace with Adobe Color and E-300 Standard](https://sntdan.github.io/Olympus-E300-Color-Profile-for-LrC/)**. Scroll through the harbor and snow scenes. Drag either divider to move both comparisons for that scene together.
- Local offline viewer & metrics: [results/comparison.html](results/comparison.html), [compare.py](compare.py), [results/comparison.json](results/comparison.json)

![OM Workspace vs. Adobe Color vs. E-300 Standard CIEDE2000 Heatmaps](results/comparison.png)

> **sRGB vs. Adobe RGB Export Note**
> All comparisons are evaluated in **sRGB** (embedded IEC 61966-2.1 ICC profile, full resolution, `0.00 EV`, As Shot WB, all sliders at `0`). Because the Harbor Boat `.ORF` was shot with in-camera Color Space set to Adobe RGB, OM Workspace defaults to exporting it in Adobe RGB unless explicitly switched to **sRGB**. Exporting both OM Workspace and Lightroom Classic in **sRGB** avoids introducing color-space conversion differences into the comparison.

| Scene | Profile (LrC, sRGB) | Overall Median ΔE₀₀ | P90 ΔE₀₀ | ΔL* | Highlights ΔE₀₀ | Chromatic ΔE₀₀ | Red ΔHue |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Harbor Boat** (ISO 100, ~5300 K) | Adobe Color | 1.77 | 4.06 | +0.60 | 1.44 | 4.13 | −11.34° |
| **Harbor Boat** (ISO 100, ~5300 K) | **E-300 Standard** | **0.52** | **1.14** | +0.16 | **0.43** | **0.47** | **+0.45°** |
| **Snow Landscape** (ISO 400, ~6150 K) | Adobe Color | 1.16 | 2.19 | −0.42 | 1.01 | 3.51 | −12.60° |
| **Snow Landscape** (ISO 400, ~6150 K) | **E-300 Standard** | **0.82** | **1.64** | +0.13 | **0.67** | **0.90** | **+0.16°** |

- On Harbor Boat, median ΔE₀₀ drops from `1.77` to `0.52` overall (`4.13 → 0.47` in chromatic regions), correcting Adobe Color's ~11°–12° hue shift across Red (`−11.34° → +0.45°`), Yellow (`−12.19° → +0.07°`), and Blue (`−12.01° → −0.56°`).
- On 100,000 synthetic sRGB colors evaluated through Adobe's hue-preserving `ProfileToneCurve`, the 3D `ProfileLookTable` achieves median ΔE₀₀ = `0.088` (P99 = `0.578`).

---

## V3 Multi WB candidate

The checked-in profile, photos and table above describe the original release. The current builder writes a separate V3 candidate to `exports/`. It leaves `profiles/` intact. The single-body V3 build was checked in Lightroom Classic 15.1.1. The published multi-body profile and examples above are unchanged.

One profile covers multiple white balances. Three custom xy anchors blend three calibrations using the selected white point, including tint. The fit uses nine continuous-light and three fluorescent presets from the ORF. The anchors are interpolation parameters, not measured lamp spectra. Changing the profile may change the displayed Kelvin and Tint at As Shot. Keep As Shot selected when comparing. The reader must support DNG 1.6 custom illuminants. Use `--dual` for A/D65 compatibility.

V3 models signed Y/Cr/Cb clipping and fixed-point chroma gain, and uses a 144 × 49 × 128 LookTable. Synthetic tests use a natural cubic tone spline and report in-gamut and signed-input errors separately. They isolate the table and curve. To compare matrix interpolation separately, run `check_white_balance.py` with the same ORFs. Its 20,000 synthetic colors per preset evaluate the calibration targets, not independent photographs. The 160 intermediate gain pairs use the nearest continuous-light preset as a proxy. This test isolates matrix interpolation, so it excludes reader rounding, RAW development and the actual OM switch logic.

On one body the mean of 12 preset medians (ΔE00) went from 0.2730 in V2 to 0.2569 in V3. The intermediate proxy went from 0.2283 to 0.2116. The 3000 K, 3900 K and FL4500 presets regressed. Two ISO 100 daylight shots helped select the anchors. For those images, median ΔE00 against OM JPEGs at 8×8 pixels per block was 0.449 → 0.460 and 0.527 → 0.489 respectively (V2 → V3, Lightroom 16-bit sRGB TIFF). These are tuning examples, not independent validation. To reproduce the comparison, import a separate copy per profile with As Shot XMP and omit numeric Temperature and Tint. Verify their rendered values in the export.

## Rebuild Locally & Customize for Your Camera Body

Factory-calibrated matrices stored in E-300 `.ORF` files vary slightly (~2–5%) from body to body. The published `E-300 Standard.dcp` averages public multi-body samples; if you want a profile matched to your own E-300 body, you can rebuild it locally:

1. **Install OM Workspace 2.3 locally** (`build_profile.py` reads `OlyLaurel.dll` read-only from your local installation; no vendor files are shipped in this repo).
2. **Prepare E-300 `.ORF` files** (your own shots, or download the public samples into `samples/`):
   - Snow Landscape (`PIXLS2878.ORF`, CC0 1.0): [raw.pixls.us #2878](https://raw.pixls.us/getfile.php/2878/nice/Olympus%20-%20E-300%20-%2016bit%20%284:3%29.ORF)
   - Harbor Boat (`RAW_OLYMPUS_E300.ORF`, copyright-free sample): [rawsamples.ch Olympus E-300](https://www.rawsamples.ch/index.php/en/olympus)
3. **Install Python 3.12 dependencies**: `numpy`, `scipy`, `pefile`, `tifffile`, `matplotlib`, `scikit-image` (plus `opencv-python` and `Pillow` for `compare.py`).

```powershell
# Generate V3 for all bodies in samples/ or for a single body
python -B build_profile.py
python -B build_profile.py "path/to/your_e300_photo.ORF"
python -B check_white_balance.py "path/to/your_e300_photo.ORF"

# Compare Lightroom exports to one OM reference. Prints JSON without changing results/
python -B compare.py "om.tif" "original.tif" "v3.tif"

# Regenerate the original JPEG comparison page
python -B compare.py
```

## Known limitations and validation

- **ISO** — Default 100/200. Optional `--iso 400`, `--iso 800` or `--iso 1600` selects a different shadow chroma curve at build time. DCP does not switch ISO tiers automatically. At ISO 400 the threshold stays near 20/255, but more chroma survives below it than at ISO 100. The 800 and 1600 thresholds rise to about 40 and 60/255.
- **White balance** — Interpolation cannot reproduce every discrete OM preset or distinguish different spectra with the same white point. The original release uses only two illuminants. See [DNG 1.7.1, chapter 6](https://helpx.adobe.com/camera-raw/desktop/dng-and-file-formats/digital-negative.html) and [DNG SDK white-point weights](https://android.googlesource.com/platform/external/dng_sdk/+/52ff589c0c55941630811c5f1af165ed7c6a63e5/source/dng_xy_coord.cpp).
- **Body and spatial processing** — Rebuild from one body to avoid averaging factory matrices. Demosaicing, local contrast, lens shading, denoising, sharpening and picture-mode overrides are outside this profile.
- **Comparison** — Export matching full-size, upright sRGB files with embedded ICC and no output sharpening. Prefer uncompressed interleaved RGB TIFF at the same bit depth (8 or 16). The explicit-path comparison reports 8/16/32 px blocks and available XMP settings. Verify As Shot, zero exposure, crop and detail settings before interpreting differences.

## License & Sample Attribution

See [LICENSE](LICENSE) for full terms:
- **Source Code (`*.py`, `viewer.html`)**: MIT License.
- **Camera Profile (`profiles/E-300 Standard.dcp`, `.zip`)**: CC BY-NC-SA 4.0 (free for non-commercial use and sharing).
- **Comparison Sample Exports (`results/*.jpg`, `results/comparison.png`)**: Derived from public, copyright-free RAW samples — `raw.pixls.us #2878` (**CC0 1.0 Public Domain**) and `rawsamples.ch` (**copyright-free public test sample**).

---

# Olympus E-300 Lightroom Classic 色彩配置文件

> **免责声明**
> 本项目为非官方个人技术研究与免费分享，与 **OM Digital Solutions**、**Olympus** 或 **Adobe** 无任何关联、授权或背书。文中提及的相机型号、文件格式及软件名称仅用于标识兼容性与技术对象。仓库中的 `.dcp` 文件按 DNG 规范独立生成，本仓库**不包含**任何从官方软件提取的二进制资源、第三方配置文件副本或原始 `.ORF` 样片。

本项目为 **Olympus E-300（Kodak CCD）** 的 `.ORF` 原始文件提供一份适用于 Adobe Lightroom Classic / Camera Raw 的非官方 DCP 配置文件 **`E-300 Standard`**。配置文件基于 E-300 MakerNote 色彩矩阵与 OM Workspace 的色调/色彩处理逻辑推导（非按单张样片拟合），用于在 Lightroom Classic 中近似还原 OM Workspace 默认设置（标准模式、普通渐变、对比度 0、饱和度 0）下的 sRGB 基础显色，同时正常使用 Lightroom 的全部后期调节功能。

---

## 安装与使用

1. 从 [GitHub Releases](https://github.com/SntDan/Olympus-E300-Color-Profile-for-LrC/releases/latest) 下载 `E-300 Standard.zip`（或解压后的 `E-300 Standard.dcp`），也可直接下载仓库中的 [profiles/E-300 Standard.zip](profiles/E-300%20Standard.zip)。
2. 在 Lightroom Classic「修改照片」模块打开 E-300 `.ORF` 照片。
3. 打开右侧「配置文件浏览器」→ 点击 **「+」→「导入配置文件」** → 选择 `E-300 Standard.zip`。
4. 选择 **`E-300 Standard`** 配置文件。
5. 如需对齐 OM Workspace 默认直出：白平衡设为「原照（As Shot）」，其余基础滑块归零，关闭自动色调；在此基础上可正常进行后续修图。

---

## 实拍对比说明（sRGB）

- **在线拖拽对比页（GitHub Pages）**：[打开 OM Workspace vs. Adobe Color / E-300 Standard 交互对比](https://sntdan.github.io/Olympus-E300-Color-Profile-for-LrC/)。向下滚动可查看码头船和雪景。拖动任一分界线，同一场景的两组对比会同步移动。
- 上方热力图（[results/comparison.png](results/comparison.png)）与本地离线对比页（[results/comparison.html](results/comparison.html)）分别展示了 Lightroom Classic 默认 **Adobe Color** 与本配置文件 **`E-300 Standard`** 相对 OM Workspace **sRGB** 直出的色差分布。

> **关于 sRGB 与 Adobe RGB 的说明**
> 码头原片在机内拍摄时色彩空间设为 Adobe RGB，因此在 OM Workspace 中默认导出会带 Adobe RGB ICC（色彩空间转换本身就会引入约 1.66 ΔE₀₀ 差异）。本项目所有对比图（`results/*_srgb.jpg`）均统一在 OM Workspace 和 Lightroom Classic 中以 **sRGB**（嵌入 IEC 61966-2.1 ICC、原尺寸、0.00 EV、原照白平衡、其余滑块归零）导出，以确保在相同色彩空间下对比。

| 场景 | LrC 配置文件（sRGB） | 全局中位 ΔE₀₀ | P90 ΔE₀₀ | ΔL* | 高光 ΔE₀₀ | 彩色区域 ΔE₀₀ | 红色色相 ΔHue |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **码头船**（ISO 100, ~5300 K） | Adobe Color | 1.77 | 4.06 | +0.60 | 1.44 | 4.13 | −11.34° |
| **码头船**（ISO 100, ~5300 K） | **E-300 Standard** | **0.52** | **1.14** | +0.16 | **0.43** | **0.47** | **+0.45°** |
| **雪景**（ISO 400, ~6150 K） | Adobe Color | 1.16 | 2.19 | −0.42 | 1.01 | 3.51 | −12.60° |
| **雪景**（ISO 400, ~6150 K） | **E-300 Standard** | **0.82** | **1.64** | +0.13 | **0.67** | **0.90** | **+0.16°** |

- 在码头船实拍中，全局中位 ΔE₀₀ 由 `1.77` 降至 `0.52`（彩色区域 `4.13 → 0.47`），修正了 Adobe Color 在红（`−11.34° → +0.45°`）、黄（`−12.19° → +0.07°`）、蓝（`−12.01° → −0.56°`）上约 11°–12° 的色相偏移。
- 在 100,000 个随机 sRGB 颜色上按 Adobe 色相保持曲线评估，三维 `ProfileLookTable` 的中位误差 ΔE₀₀ = `0.088`（P99 = `0.578`）。

---

## V3 Multi WB 测试版

仓库内的 `profiles/`、对比照片和上方实拍指标均属于原发布版。当前脚本将 V3 写入 `exports/`，保留原版。已用 Lightroom Classic 15.1.1 检查 V3 单机版。

同一份 DCP 随白平衡变化。脚本读取 9 组连续光源和 3 组荧光灯矩阵，拟合 3 组标定参数，依据白点的色温和色调共同插值。三个自定义白点用于控制插值，不代表实测灯光光谱。切换配置文件后，原照白平衡的色温或色调读数可能变化。比较时请保留「原照」。读取器需要支持 DNG 1.6 自定义光源。如有兼容问题，可加 `--dual` 构建 A/D65 双光源版。

V3 模拟带符号的 Y/Cr/Cb 限幅和定点色度增益，LookTable 加密到 144 × 49 × 128。构建自检采用自然三次样条，分别统计普通颜色和含负通道的压力样本，仅衡量查表与曲线误差。`check_white_balance.py` 单独评估矩阵插值，每档使用 20,000 个合成颜色。另取 160 组中间增益，以最近的连续光源预设近似目标。这项测试不包含软件取整、解码和 OM 实际切换逻辑。

单机测试中，12 档 ΔE00 中位数的均值从 V2 的 0.2730 降到 V3 的 0.2569，中间增益从 0.2283 降到 0.2116。3000 K、3900 K 和 FL4500 有回退。选取白点时参考了两张 ISO 100 日光实拍，LrC 导出 16 位 sRGB TIFF，配准后按 8×8 像素分块，与 OM JPEG 的 ΔE00 中位数分别从 0.449 变为 0.460、从 0.527 变为 0.489。这两张图参与调校，不能替代独立实拍验证。复测时为每个配置文件分别导入 ORF 副本，在 XMP 中指定原照白平衡并省略色温和色调数值，导出后核对实际读数。

## 本地重建与单机定制

不同 E-300 机身出厂矩阵存在约 2–5% 差异，仓库中的 `E-300 Standard.dcp` 取自公开多机身均值。如需自行重建或用自己拍摄的 ORF 生成匹配单机矩阵的版本：

1. 本机安装 **OM Workspace 2.3**（脚本仅只读访问本机 `OlyLaurel.dll`）。
2. 准备 E-300 `.ORF` 文件（自己的照片，或自行从上述 `raw.pixls.us #2878` 与 `rawsamples.ch` 下载公开样片放入 `samples/`）。
3. 安装 Python 3.12 依赖：`numpy`、`scipy`、`pefile`、`tifffile`、`matplotlib`、`scikit-image`（运行 `compare.py` 另需 `opencv-python`、`Pillow`）。

```powershell
# 使用 samples/ 中的所有机身，或只使用自己的 ORF 构建单机版
python -B build_profile.py
python -B build_profile.py "path/to/your_e300_photo.ORF"
python -B check_white_balance.py "path/to/your_e300_photo.ORF"

# 同一张照片依次传入 OM 参考图、LrC 原版和 V3 导出图，输出 JSON，不改动 results/
python -B compare.py "om.tif" "original.tif" "v3.tif"

# 重新生成原发布版的 JPEG 实拍对比页
python -B compare.py
```

## 已知限制与验证条件

- **ISO**　默认使用 ISO 100/200 参数。可在构建时指定 `--iso 400`、`--iso 800` 或 `--iso 1600`，DCP 不随 ISO 自动切换。ISO 400 的暗部阈值仍约为 20/255，阈值以下比 ISO 100 保留更多色度。ISO 800 和 1600 的阈值分别提高到约 40/255 和 60/255。
- **白平衡**　原发布版使用双光源。V3 通过三个白点连续插值，无法精确复现所有离散切换，也无法区分白点相同而光谱不同的光源。
- **机身及空间处理**　单机重建可以避免机身矩阵取平均。配置文件不复现去马赛克、局部对比度、镜头阴影补偿、降噪、锐化和机内风格覆盖。
- **实拍对比**　使用同尺寸、方向正确、嵌入 sRGB ICC 的导出图，关闭输出锐化，优先选相同位深的无压缩 RGB 交错 TIFF（8 或 16 位）。指定路径时会输出 8、16、32 像素分块统计及可读取的 XMP 设置。对比前核对原照白平衡、曝光归零、裁切和细节设置。

## 开源协议与样片版权声明

详见 [LICENSE](LICENSE)：
- **源代码（`*.py`、`viewer.html`）**：MIT License。
- **配置文件（`profiles/E-300 Standard.dcp` / `.zip`）**：CC BY-NC-SA 4.0（署名-非商业性使用-相同方式共享 4.0 国际）。
- **对比结果图（`results/*.jpg`、`results/comparison.png`）**：派生自两张无版权限制的公开 E-300 样片——雪景来自 `raw.pixls.us #2878`（**CC0 1.0 公有领域**），码头船来自 `rawsamples.ch`（**无版权测试样片**）。
