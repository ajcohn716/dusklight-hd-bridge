# HD Bridge for Dusklight

Build a local DDS texture pack from your own Twilight Princess HD dump
and GameCube ISO. HD Bridge runs on Linux. The download contains the
generator and tests only. Run it outside the game before installing the
generated textures.

A US HD and PAL GameCube test produced 5,607 replacements for 5,691 unique
indexed textures, including all 118 item-icon entries. Some entries share
a texture. These counts measure file coverage. Only a subset was visually
checked in game. Expect some original textures and unchanged HUD artwork.
The loose pack was tested with Dusklight 1.1.1. The 2.x packaging path
is experimental. Package structure and group selection have been tested
locally. In-game testing of 2.x is pending.

This unofficial community project was developed with AI assistance.
Only distribute the source ZIP.
Keep all dumps, keys, converted files, logs and indexes private. Run locally
with Python 3.10+, NumPy and the xxHash shared library (Arch package xxhash).
Use a separate private working directory for generated files.

## Build

1. Use your own decrypted Twilight Princess HD content folder. For a WUD,
   the optional wrapper requires Java, [JWUDTool](https://github.com/Maschell/JWUDTool/releases),
   the matching binary disc key and your own Wii U common key. It stages
   temporary symlinks and requests full local extraction. Use a new output
   directory with enough space. Tested with JWUDTool 0.4 and a US WUD.
2. Index your own uncompressed GameCube ISO. Audit the HD packs before converting.
3. Use [GTX-Extractor](https://github.com/aboood40091/GTX-Extractor)
   with its sibling modules in place. Cython and a C compiler greatly speed up conversion. Every run needs a fresh output path.

```sh
umask 077
mkdir -p private
python3 extract.py game.wud disc.key common.key JWUDTool.jar private/hd
python3 index_gc.py game.iso > private/index.csv
python3 build.py private/index.csv private/hd private/audit
python3 build.py private/index.csv private/hd private/build --converter /path/to/gtx_extract.py
```

When starting with decrypted content, skip extract.py, create private/ and
substitute your content directory for private/hd. Check report.csv. For
manual matches add --overrides matches.csv to the build command. Each row
has the exact relative pack path, member including any #index and desired DDS filename
without a header. Get the first two fields from the report and the third
from column four of the GameCube index. Use the original index name without the mip marker. The index lists archive, model, texture, target and material bindings. Regenerate
the index after updating the tool so particle banks, palette padding and
renamed materials are included.

The build writes report.csv with each input candidate and coverage.csv
with each GameCube texture reference and its selected HD source. A blank
source means no replacement for that target. Several references can share
one target. The audit without --converter only checks names and bindings.
Consult coverage.csv from a full build for actual results.

## Dusklight 2.x

If you downloaded HD Bridge from the mod catalog, keep the original
.dusk installed for its setup panel. Extract a copy using unzip and
open res/generator in a terminal before following the Build steps above.
The generator needs Linux and the external dependencies listed above.
The game does not read your dump or run Python.

After conversion, choose groups in the HD Bridge panel and copy the
packaging command. To package all groups, run this in the generator folder.

```sh
python3 package.py private/build private/HD-Local.dusk
```

Install the resulting HD-Local.dusk in Dusklight and enable HD Bridge ·
Local Textures. Disable other packs covering the same textures. Keep this
generated package private. To change groups, package to a fresh output
path and replace the previous local pack. A shared texture can appear in
more than one group. The item group includes Collection screen graphics.

## Dusklight 1.1.1

Close Dusklight. Back up and temporarily move other packs outside
texture_replacements to avoid duplicate names. Copy the generated GZ2 folder
contents into a new subdirectory of
~/.local/share/TwilitRealm/Dusklight/texture_replacements/GZ2/ and enable
texture replacements. Check rendering in game. Remove only that new
subdirectory to undo, then restore other packs. No automatic install.

## Limits and tests

The builder pairs HD GTX image slots with texture names from the paired
archive or particle bank. It uses archive, model and texture names, then
unique names within that archive. It also reads the MAT3 and MAT4 tables
to associate renamed textures with the same material and sampler in the
same model. A few archive-specific aliases handle moved artwork. These
are best-effort matches. Shared targets can only show one image. Explicit
overrides take priority, followed by direct matches and item icons, then
resolution, with the item archive preferred over file select at equal size.
Alternates are listed in report.csv. For padded palette indices outside the
palette, the builder uses Aurora's palette wildcard while retaining the full
pixel hash. The builder uses BC1 or RGBA8 and splits mip levels into Aurora sidecar files. A target
like tex1_32x32_HASH_14.dds with mips becomes tex1_32x32_m_HASH_14.dds
and tex1_32x32_m_HASH_14_mip1.dds, etc.

The GameCube index is generated from the destination ISO regardless of
region. The matcher recognizes regional Title and Logo archive suffixes and
the equivalent title wordmark and shadow names. Language-specific layouts
and fonts stay separate. The US HD dump with a PAL GameCube ISO has been
tested in Dusklight 1.1.1 at the title screen and Hyrule Castle. Other region
pairs remain unverified. The PAL copyright line retains its original artwork.

The default includes same-size HD sources. These may look identical.
Use --upgrades-only to exclude equal dimensions. Different aspect ratios
are accepted for world and item textures since UVs use relative positions.
Some HUD layouts need stricter filtering. Changed UVs, palettes and models
can cause visual differences. Seasonal fishing pond cliff artwork uses
the spring version because one GameCube hash cannot change by season.

Use --jobs 1 to limit memory. The reader handles Yaz0/RARC archives,
BTI, J3D TEX1, JPAC2-10 particle banks, raw or compressed TMPK and GTX.
Keep the HD content/res and content/tex folders together. The tool skips
unresolved mappings and incompatible shapes. It does not port models,
animations, audio, font rendering, videos or newer .dusk bundles.

Run the synthetic tests with Pillow installed and the converter available.

```sh
GTX_EXTRACT=/path/to/gtx_extract.py python3 -m unittest -v
```

Format references include [Aurora](https://github.com/encounter/aurora/blob/3643a369ad47d8acca8d73dba462eab2ee2bd150/lib/gfx/texture_replacement.cpp)
and [TMPK](https://github.com/zeldamods/tmpk).
