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

- **Interactive drag-to-compare page (live on GitHub Pages)**: [OM Workspace vs. Adobe Color & E-300 Standard](https://sntdan.github.io/Olympus-E300-Color-Profile-for-LrC/)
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

## Rebuild Locally & Customize for Your Camera Body

Factory-calibrated matrices stored in E-300 `.ORF` files vary slightly (~2–5%) from body to body. The published `E-300 Standard.dcp` averages public multi-body samples; if you want a profile matched to your own E-300 body, you can rebuild it locally:

1. **Install OM Workspace 2.3 locally** (`build_profile.py` reads `OlyLaurel.dll` read-only from your local installation; no vendor files are shipped in this repo).
2. **Prepare E-300 `.ORF` files** (your own shots, or download the public samples into `samples/`):
   - Snow Landscape (`PIXLS2878.ORF`, CC0 1.0): [raw.pixls.us #2878](https://raw.pixls.us/getfile.php/2878/nice/Olympus%20-%20E-300%20-%2016bit%20%284:3%29.ORF)
   - Harbor Boat (`RAW_OLYMPUS_E300.ORF`, copyright-free sample): [rawsamples.ch Olympus E-300](https://www.rawsamples.ch/index.php/en/olympus)
3. **Install Python 3.12 dependencies**: `numpy`, `scipy`, `pefile`, `tifffile`, `matplotlib`, `scikit-image` (plus `opencv-python` and `Pillow` for `compare.py`).

```powershell
# Rebuild using all E-300 ORFs in samples/ (automatically deduplicated per camera serial)
python -B build_profile.py

# Build a custom profile tailored to your own E-300 body
python -B build_profile.py "path/to/your_e300_photo.ORF" --name "E-300 Standard Custom"

# Re-run the comparison report & heatmaps on results/
python -B compare.py
```

---

## Known Limitations & Trade-offs

- **Single ISO Profile & High-ISO Shadow Color Noise**: DNG camera profiles cannot switch automatically based on ISO. As a practical compromise to avoid shipping separate per-ISO profiles, this profile uses the ISO 100/200 shadow-chroma curve for all shots. OM Workspace applies stronger shadow desaturation at higher ISOs to hide CCD color noise. With this profile, ISO 400 behaves identically above `20/255` and differs only slightly in near-black shadows (`< 20/255`, ≤ 0.81 ΔE₀₀). At **ISO 800 / 1600**, however, shadows are not aggressively desaturated as in OM Workspace, so shadow color noise will look more noticeable—use Lightroom Classic's **Color Noise Reduction** as needed.
- **Illuminants**: DNG supports dual-illuminant (2856 K / 6504 K) interpolation. Continuous-spectrum lighting (daylight, tungsten) matches closely, while discontinuous spectra such as fluorescent lighting may differ slightly from OM Workspace's dedicated fluorescent matrices.
- **Spatial Processing & In-Camera Picture Modes**: DCP profiles only perform per-pixel color and tone mapping. Demosaicing, sharpening, local detail processing, and in-camera Vivid / Contrast / Saturation overrides are not replicated.
- **Unit-to-Unit Matrix Variation**: Different E-300 bodies carry slightly different factory matrices (~2–5%); rebuilding with your own `.ORF` files removes this variance.

---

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

- **在线拖拽对比页（GitHub Pages）**：[打开 OM Workspace vs. Adobe Color / E-300 Standard 交互对比](https://sntdan.github.io/Olympus-E300-Color-Profile-for-LrC/)（默认并排显示码头船两组对齐后的拖拽对比，支持同步滑动与切换雪景）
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

## 本地重建与单机定制

不同 E-300 机身出厂矩阵存在约 2–5% 差异，仓库中的 `E-300 Standard.dcp` 取自公开多机身均值。如需自行重建或用自己拍摄的 ORF 生成匹配单机矩阵的版本：

1. 本机安装 **OM Workspace 2.3**（脚本仅只读访问本机 `OlyLaurel.dll`）。
2. 准备 E-300 `.ORF` 文件（自己的照片，或自行从上述 `raw.pixls.us #2878` 与 `rawsamples.ch` 下载公开样片放入 `samples/`）。
3. 安装 Python 3.12 依赖：`numpy`、`scipy`、`pefile`、`tifffile`、`matplotlib`、`scikit-image`（运行 `compare.py` 另需 `opencv-python`、`Pillow`）。

```powershell
# 使用 samples/ 中的全部 ORF 重建（自动按机身序列号去重平均）
python -B build_profile.py

# 使用自己 E-300 拍的 ORF 生成专属机身矩阵版
python -B build_profile.py "path/to/your_e300_photo.ORF" --name "E-300 Standard Custom"

# 重新运行实拍色差对比、热力图与滑动对比页
python -B compare.py
```

---

## 已知限制与取舍

- **单一 ISO 配置与高感暗部彩噪**：DNG 配置文件不支持按 ISO 自动切换。出于实用妥协，本项目只提供一个基于 ISO 100/200 暗部色度参数的版本，而没有按挡位拆成多份配置。OM Workspace 在高 ISO 下会对暗部做更强的去色以压制 CCD 彩噪；使用本配置处理 ISO 400 照片时，亮于 `20/255` 的区域与 OM 一致，仅在极暗部（`< 20/255`）有轻微差异（≤ 0.81 ΔE₀₀）；但在 **ISO 800 / 1600** 下，暗部不会像 OM Workspace 那样自动大幅去色，暗部彩噪会更明显，建议在 Lightroom Classic 中配合「颜色杂色减少」处理。
- **光源插值限制**：DNG 仅支持双光源（2856 K / 6504 K）插值；日光、白炽灯等连续光谱下匹配较好，荧光灯等非连续光谱下可能与 OM Workspace 的专用荧光灯矩阵略有差异。
- **空间处理与机内风格**：DCP 仅做逐像素色彩与色调映射，不复现去马赛克、锐化、局部细节处理以及机内鲜艳模式、对比度/饱和度调整。
- **机身个体差异**：不同 E-300 机身的出厂校准矩阵存在约 2–5% 差异，如追求与自己机器最贴合的效果，可用上方命令直接读取自己的 `.ORF` 重新生成。

---

## 开源协议与样片版权声明

详见 [LICENSE](LICENSE)：
- **源代码（`*.py`、`viewer.html`）**：MIT License。
- **配置文件（`profiles/E-300 Standard.dcp` / `.zip`）**：CC BY-NC-SA 4.0（署名-非商业性使用-相同方式共享 4.0 国际）。
- **对比结果图（`results/*.jpg`、`results/comparison.png`）**：派生自两张无版权限制的公开 E-300 样片——雪景来自 `raw.pixls.us #2878`（**CC0 1.0 公有领域**），码头船来自 `rawsamples.ch`（**无版权测试样片**）。
