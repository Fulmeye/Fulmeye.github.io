const biomeData = {
  forest: {
    label: "Forest",
    image: "assets/Forest_background_10.webp",
    alt: "Forest biome backdrop",
    note: "Oak, birch & spruce woodlands with smooth border fades."
  },
  desert: {
    label: "Desert",
    image: "assets/Desert_background_1.webp",
    alt: "Desert biome backdrop",
    note: "Sunlit dunes, sandstone ridges, and desert cacti."
  },
  snow: {
    label: "Snow",
    image: "assets/Snow_biome_background_6.webp",
    alt: "Snow biome backdrop",
    note: "Frozen peaks, snow layers, and throwable snowballs."
  }
};

const backdrop = document.getElementById("heroBackdrop");
const note = document.getElementById("biomeNote");
const buttons = document.querySelectorAll(".biome-button");

buttons.forEach((button) => {
  button.addEventListener("click", () => {
    const biome = biomeData[button.dataset.biome];
    if (!biome) return;
    backdrop.style.backgroundImage = `url("${biome.image}")`;
    backdrop.setAttribute("aria-label", biome.alt);
    note.textContent = biome.note;
    buttons.forEach((item) => {
      const active = item === button;
      item.classList.toggle("active", active);
      item.setAttribute("aria-pressed", String(active));
    });
  });
});

// Missing media stays visibly identified instead of showing a broken-image icon.
document.querySelectorAll("img[data-fallback]").forEach((img) => {
  img.addEventListener("error", () => {
    const frame = img.closest(".image-frame");
    if (!frame || frame.querySelector(".media-placeholder")) return;
    img.hidden = true;
    const placeholder = document.createElement("div");
    placeholder.className = "media-placeholder";
    placeholder.textContent = `Add ${img.getAttribute("src")} to display this game render`;
    placeholder.style.cssText = "padding:35px 20px;text-align:center;color:#a6b3a6;font:12px 'DM Mono',monospace;max-width:520px";
    frame.appendChild(placeholder);
  }, { once: true });
});
