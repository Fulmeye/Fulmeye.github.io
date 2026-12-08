# Everdeep V52 — GitHub Pages Website

This is a static HTML/CSS/JavaScript conversion of the React/TanStack showcase you provided. It does not need React, a build step, or npm.

## Publish with GitHub Pages

1. Create or open the GitHub repository for your website.
2. Upload `index.html`, `style.css`, `script.js`, and the `assets` folder to the repository root.
3. In the repository, open **Settings → Pages**.
4. Under **Build and deployment**, choose **Deploy from a branch**.
5. Select the `main` branch and `/ (root)`, then save.
6. Wait for GitHub Pages to publish the site.

## Add the V52 media assets

The V52 imports in the supplied React code referenced asset JSON files, but those JSON wrappers and the underlying media files were not included with the code. Put the original media files in this `assets/` folder using these exact filenames:

### Biome backgrounds
- `Forest_background_10.webp`
- `Desert_background_1.webp`
- `Snow_biome_background_6.webp`

### Game images
- `everdeep_v52_world_showcase.png`
- `everdeep_v52_item_sheet.png`
- `everdeep_v52_creative_catalogue.png`

### Soundtrack
- `music.menu.beginning_2.ogg`
- `music.game.subwoofer_lullaby.ogg`
- `music.game.mice_on_venus.ogg`

The page already points to these filenames. Until the files are added, the biome area uses a fallback color and the render panels show an explanatory placeholder. Audio players will appear but cannot play missing files.

## Notes

- This page reproduces the supplied V52 showcase content and interaction in plain web technologies.
- The Python/Pygame game itself does not run inside the browser from this page. This is a showcase website.
- The feature descriptions and counts are retained from the supplied V52 code; they have not been independently verified.
