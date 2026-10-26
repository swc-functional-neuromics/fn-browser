(function () {
  const slider = document.getElementById("slice-slider");
  if (!slider) return; // no displayable channels - nothing to scrub

  const readout = document.getElementById("slice-readout");
  const panels = document.querySelectorAll(".channel-panel");
  const form = document.getElementById("qc-form");

  let currentSlice = 0;

  // Shows one channel's image at the given slice index, or swaps in
  // the "missing" placeholder if that channel doesn't have that many
  // slices (channels can have different slice counts). `panel` is one
  // ".channel-panel" block - there's one of these per channel in the
  // viewer, each with its own <img>, placeholder, and checkbox.
  //
  // Only fetches/shows a panel's image if its own show/hide checkbox
  // is checked - scrubbing shouldn't read and contrast-adjust a
  // channel the user has deliberately hidden.
  function updatePanel(panel, index) {
    const img = panel.querySelector(".slice-img");
    const missing = panel.querySelector(".slice-missing");
    if (!img) return; // channel couldn't be displayed at all

    const checkbox = panel.querySelector(".toggle-channel");
    if (checkbox && !checkbox.checked) return;

    const nSlices = parseInt(panel.dataset.nSlices, 10);
    if (index < nSlices) {
      img.hidden = false;
      if (missing) missing.hidden = true;
      // Setting .src is what actually triggers the browser to fetch
      // the new slice's PNG from the server (GET .../slice/<channel>/<index>.png).
      img.src = panel.dataset.sliceBase + index + ".png";
    } else {
      img.hidden = true;
      if (missing) missing.hidden = false;
    }
  }

  // The single place that moves the whole viewer to a given slice:
  // remembers it (so re-checking a channel later knows where to come
  // back to), updates every channel panel's image, updates the "x / y"
  // readout text, and syncs the slice into the URL. Both the slider's
  // own "input" event and the keyboard handler below call this rather
  // than updating panels/the readout themselves, so there's one code
  // path for "the current slice changed."
  function setSlice(index) {
    currentSlice = index;
    panels.forEach((panel) => updatePanel(panel, index));

    if (readout) {
      const max = parseInt(slider.max, 10);
      readout.textContent = (index + 1) + " / " + (max + 1);
    }

    // Mirrored to the URL so reloading or sharing a link keeps the
    // slice position, and copied onto the form so saving a verdict
    // (a full page navigation via the 303 redirect) doesn't lose it.
    // replaceState, not a plain `location.hash =` assignment, so
    // scrubbing through a few hundred slices doesn't fill up the
    // browser's back-button history with one entry per slice.
    history.replaceState(null, "", "#z=" + index);
    if (form) {
      form.action = form.action.split("#")[0] + location.hash;
    }
  }

  slider.addEventListener("input", () => {
    setSlice(parseInt(slider.value, 10));
  });

  // Listens on the whole document, not just the slider, so arrow keys
  // scrub slices no matter where the page's focus happens to be -
  // you don't have to click the slider first.
  document.addEventListener("keydown", (event) => {
    const target = event.target;
    // Text entry should type normally. The slider itself is also an
    // <input>, but of type "range" - it must still reach the ±10
    // shift-step logic below, not just its own native ±1 arrow
    // handling, so it's deliberately not treated as text entry.
    const isTextEntry =
      target.tagName === "TEXTAREA" ||
      (target.tagName === "INPUT" && target.type !== "range");
    if (isTextEntry) return;

    // Left/right steps by 1 slice; holding Shift steps by 10, for
    // scrubbing quickly through a long stack. Any other key falls
    // through the `return` below and is left alone (e.g. Tab, Space).
    let step = null;
    if (event.key === "ArrowLeft") step = event.shiftKey ? -10 : -1;
    if (event.key === "ArrowRight") step = event.shiftKey ? 10 : 1;
    if (step === null) return;

    // Stops the page from scrolling on arrow keys, and - when the
    // slider itself has focus - stops the browser's own native ±1
    // range-arrow handling from also firing and fighting with the
    // step size we just picked above.
    event.preventDefault();
    const max = parseInt(slider.max, 10);
    const next = Math.min(max, Math.max(0, parseInt(slider.value, 10) + step));
    slider.value = next;
    setSlice(next);
  });

  // One show/hide checkbox per channel. `.closest(".channel-panel")`
  // walks up from the checkbox to the panel it belongs to, since this
  // same handler is wired to every channel's checkbox in the loop.
  document.querySelectorAll(".toggle-channel").forEach((checkbox) => {
    checkbox.addEventListener("change", () => {
      const panel = checkbox.closest(".channel-panel");
      const cannotDisplay = panel.querySelector(".cannot-display");
      if (cannotDisplay) {
        // This channel never had an image to show in the first place
        // (e.g. an unsupported TIFF shape) - just toggle the message
        // explaining that, instead of touching an <img> that doesn't
        // exist on this panel.
        cannotDisplay.hidden = !checkbox.checked;
        return;
      }
      if (checkbox.checked) {
        // Re-checking: show the slice we're currently on, not slice 0
        // or whatever this panel last happened to display.
        updatePanel(panel, currentSlice);
      } else {
        // Unchecking: hide whichever of the image/placeholder is
        // currently shown, without changing which slice is selected.
        panel.querySelectorAll(".slice-img, .slice-missing").forEach((el) => {
          el.hidden = true;
        });
      }
    });
  });

  const match = location.hash.match(/^#z=(\d+)$/);
  const max = parseInt(slider.max, 10);
  const initial = match ? Math.min(max, Math.max(0, parseInt(match[1], 10))) : 0;
  slider.value = initial;
  setSlice(initial);
})();
