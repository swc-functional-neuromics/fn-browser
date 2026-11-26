(function () {
  const slider = document.getElementById("slice-slider");
  if (!slider) return; // no displayable channels - nothing to scrub

  const readout = document.getElementById("slice-readout");
  const panels = document.querySelectorAll(".channel-panel");
  const form = document.getElementById("qc-form");

  let currentSlice = 0;

  // ---------------------------------------------------------------
  // Navigation: moving the whole viewer to a slice
  // ---------------------------------------------------------------

  // The single place that moves the whole viewer to a given slice.
  // Clamps the index to the slider's range, then moves the slider,
  // remembers the slice (so re-checking a channel later knows where to
  // come back to), updates every channel panel's image and the "x / y"
  // readout, moves the registration plot's cursor, and syncs the slice
  // into the URL. Every way of changing slice calls this, so there's
  // one code path for "the current slice changed."
  function goToSlice(index) {
    const max = parseInt(slider.max, 10);
    index = Math.min(max, Math.max(0, index));
    slider.value = index;
    currentSlice = index;
    panels.forEach((panel) => updatePanel(panel, index));

    if (readout) {
      readout.textContent = (index + 1) + " / " + (max + 1);
    }

    if (plotCursor) {
      const x = plotLeft + index * plotStep;
      plotCursor.setAttribute("x1", x);
      plotCursor.setAttribute("x2", x);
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
    goToSlice(parseInt(slider.value, 10));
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
    // Checkboxes and radios aren't either: a just-clicked channel or
    // contrast-mode toggle keeps focus, and arrows should still scrub
    // rather than move the radio selection.
    const isTextEntry =
      target.tagName === "TEXTAREA" ||
      (target.tagName === "INPUT" && !["range", "checkbox", "radio"].includes(target.type));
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
    // step size we just picked above (likewise a focused radio's own
    // arrow-key selection change).
    event.preventDefault();
    goToSlice(parseInt(slider.value, 10) + step);
  });

  // ---------------------------------------------------------------
  // Channel panels: one per channel, each with its own image,
  // show/hide checkbox, and contrast controls
  // ---------------------------------------------------------------

  // "" in auto mode; "?low=X&high=Y" in manual mode, read live from the
  // panel's own radio/number inputs rather than tracked separately, so
  // there's one source of truth for a panel's contrast state.
  function contrastQuery(panel) {
    const manual = panel.querySelector(".contrast-manual");
    if (!manual || !manual.checked) return "";
    const min = panel.querySelector(".contrast-min");
    const max = panel.querySelector(".contrast-max");
    if (!min || !max || min.value === "" || max.value === "") return "";
    return "?low=" + encodeURIComponent(min.value) + "&high=" + encodeURIComponent(max.value);
  }

  // Panel -> function that asks for a new image URL. Each panel has at
  // most one image request in flight: while one is loading, newer URLs
  // only replace `latest`, and that is requested once the current
  // one finishes. Scrubbing then skips the slices passed over, rather
  // than making the server read every one of them, which on slow
  // storage left the image lagging behind the slider.
  const requestImage = new Map();
  panels.forEach((panel) => {
    const img = panel.querySelector(".slice-img");
    if (!img) return; // channel couldn't be displayed at all

    // imgSrc: the URL the <img> is set to - on its way while loading,
    // on screen once loaded. latest: the newest URL asked for, which
    // imgSrc catches up to when the current image finishes.
    // getAttribute gives the template's src as written (.src would make
    // it absolute), to compare like with like against the URLs built
    // in updatePanel. That src is already loading when this runs.
    let imgSrc = img.getAttribute("src");
    let latest = imgSrc;
    let loading = !img.complete;

    // Setting .src is what makes the browser fetch the slice's PNG
    // (GET .../slice/<channel>/<index>.png). A URL equal to imgSrc
    // isn't set again: the browser wouldn't refetch it, so no load
    // event would arrive to clear `loading`.
    const loadNext = () => {
      loading = latest !== imgSrc;
      if (loading) {
        imgSrc = latest;
        img.src = latest;
      }
    };
    // Error too, so one failed slice (e.g. a 422) doesn't stop the
    // panel requesting any more.
    img.addEventListener("load", loadNext);
    img.addEventListener("error", loadNext);

    requestImage.set(panel, (url) => {
      latest = url;
      if (!loading) loadNext();
    });
  });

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
      requestImage.get(panel)(panel.dataset.sliceBase + index + ".png" + contrastQuery(panel));
    } else {
      img.hidden = true;
      if (missing) missing.hidden = false;
    }
  }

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

  // Per-channel auto/manual contrast toggle. Switching to manual seeds
  // the min/max fields with whatever auto mode is currently showing
  // for this slice - the starting point the user then adjusts from -
  // rather than leaving them blank or guessing at a default.
  // The min/max inputs' visibility follows the radios via CSS, so
  // nothing here shows or hides them.
  panels.forEach((panel) => {
    const autoRadio = panel.querySelector(".contrast-auto");
    const manualRadio = panel.querySelector(".contrast-manual");
    if (!autoRadio || !manualRadio) return; // channel couldn't be displayed at all

    const minInput = panel.querySelector(".contrast-min");
    const maxInput = panel.querySelector(".contrast-max");
    const rerender = () => updatePanel(panel, currentSlice);

    manualRadio.addEventListener("change", () => {
      // Clamped to this channel's own last slice, since channels can
      // be shorter than the slider's range.
      const index = Math.min(currentSlice, parseInt(panel.dataset.nSlices, 10) - 1);
      fetch(panel.dataset.contrastBase + index + ".json")
        .then((response) => response.json())
        .then((range) => {
          minInput.value = range.low;
          maxInput.value = range.high;
          rerender();
        });
    });

    autoRadio.addEventListener("change", rerender);
    [minInput, maxInput].forEach((input) => {
      input.addEventListener("change", rerender);
    });
  });

  // ---------------------------------------------------------------
  // Registration plot: a cursor that follows the slice, and
  // click-to-jump
  // ---------------------------------------------------------------

  // Absent when the derivative has no slice table. Its data-*
  // attributes give the slice <-> x mapping in the SVG's own viewBox
  // units.
  const plot = document.querySelector(".registration-plot");
  const plotCursor = plot && plot.querySelector(".slice-cursor");
  const plotSlices = plot && parseInt(plot.dataset.nSlices, 10);
  const plotLeft = plot && parseFloat(plot.dataset.plotLeft);
  // Viewbox units per slice; max(..., 1) keeps a 1-slice table at the
  // left edge, matching how the server drew it.
  const plotStep = plot && parseFloat(plot.dataset.plotWidth) / Math.max(plotSlices - 1, 1);

  // Clicking the plot jumps to the slice nearest the click, so a spike
  // spotted there can be looked at straight away. getScreenCTM converts
  // the click from screen pixels into the SVG's viewBox units, which is
  // what plotLeft/plotStep are in, whatever size the plot is drawn at.
  if (plot) {
    plot.addEventListener("click", (event) => {
      const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(
        plot.getScreenCTM().inverse()
      );
      const index = Math.round((point.x - plotLeft) / plotStep);
      // Capped at the plot's own last slice too, since a click in its
      // right margin can land past it when the table has fewer slices
      // than the slider.
      goToSlice(Math.min(index, plotSlices - 1));
    });
  }

  // ---------------------------------------------------------------
  // Start-up: the slice from the URL (#z=N), else the first. Runs
  // last, since goToSlice reads the plot's constants above.
  // ---------------------------------------------------------------

  const match = location.hash.match(/^#z=(\d+)$/);
  goToSlice(match ? parseInt(match[1], 10) : 0);
})();
