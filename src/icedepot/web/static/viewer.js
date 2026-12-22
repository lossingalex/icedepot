// SPDX-License-Identifier: Apache-2.0
// IceDepot viewer (specs/archive-browsing): opens a tile of a grid full screen, with the facts
// of the file beside it and the other files of the page below. A photo shows its largest stored
// still; a video plays its preview clip, else its poster. A Live Photo shows its still with the
// clip of its video ready to play. Share and Delete open in a sheet over it (htmx).
// Without this script each tile and each button is a plain link to a page.
(function () {
  "use strict";

  var viewer = document.querySelector("dialog.viewer");
  var sheet = document.querySelector("dialog.sheet");
  if (!viewer || !sheet || typeof viewer.showModal !== "function" || !window.htmx) {
    return;
  }
  var links = Array.prototype.slice.call(document.querySelectorAll("a[data-view]"));
  var media = viewer.querySelector(".viewer-media");
  var info = viewer.querySelector(".viewer-info");
  var strip = viewer.querySelector(".filmstrip");
  var sheetBody = sheet.querySelector("#sheet-body");
  var current = -1;
  var waiting = 0;
  var NO_ANSWER = "IceDepot did not answer. Check that it still runs, then load this page again.";

  function empty(element) {
    while (element.firstChild) {
      element.removeChild(element.firstChild);
    }
  }

  function clear() {
    var video = media.querySelector("video");
    if (video) {
      video.pause();
    }
    empty(media);
  }

  function element(link) {
    var data = link.dataset;
    var made;
    if (data.clip || data.motion) {
      made = document.createElement("video");
      made.src = data.clip || data.motion;
      made.poster = data.still;
      made.controls = true;
      made.playsInline = true;
      made.setAttribute("aria-label", data.name);
      if (data.clip) {
        made.autoplay = true;
      } else {
        made.preload = "none";
      }
      return made;
    }
    made = document.createElement("img");
    made.alt = data.name;
    if (data.still) {
      made.src = data.still;
      return made;
    }
    made.src = data.icon;
    made.className = "type";
    var box = document.createElement("div");
    box.className = "no-preview";
    box.appendChild(made);
    box.appendChild(document.createTextNode("No preview is stored for this file."));
    return box;
  }

  function load(url, target) {
    window.htmx.ajax("GET", url, { source: target, target: target, swap: "innerHTML" });
  }

  function fillStrip() {
    links.forEach(function (link, index) {
      var button = document.createElement("button");
      var picture = document.createElement("img");
      var own = link.querySelector("img");
      button.type = "button";
      button.dataset.index = String(index);
      button.setAttribute("aria-label", link.dataset.name);
      picture.src = own.getAttribute("src");
      picture.alt = "";
      picture.loading = "lazy";
      button.appendChild(picture);
      strip.appendChild(button);
    });
  }

  function show(index) {
    if (index < 0 || index >= links.length) {
      return;
    }
    if (!strip.firstChild) {
      fillStrip();
    }
    if (strip.children[current]) {
      strip.children[current].removeAttribute("aria-current");
    }
    current = index;
    var link = links[index];
    clear();
    media.appendChild(element(link));
    viewer.querySelector("[data-name]").textContent = link.dataset.name;
    viewer.querySelector("[data-position]").textContent = index + 1 + " of " + links.length;
    viewer.querySelector('[data-action="previous"]').disabled = index === 0;
    viewer.querySelector('[data-action="next"]').disabled = index === links.length - 1;
    if (!viewer.open) {
      viewer.showModal();
    }
    strip.children[index].setAttribute("aria-current", "true");
    strip.children[index].scrollIntoView({ block: "nearest", inline: "center" });
    // The buttons beside a file act on that file: never leave those of the file before.
    empty(info);
    window.clearTimeout(waiting);
    waiting = window.setTimeout(function () {
      load(link.getAttribute("href"), info);
    }, 90);
  }

  links.forEach(function (link, index) {
    link.addEventListener("click", function (event) {
      if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey) {
        return;
      }
      event.preventDefault();
      show(index);
    });
  });

  viewer.addEventListener("click", function (event) {
    var button = event.target.closest("button");
    if (!button) {
      return;
    }
    var action = button.dataset.action;
    if (button.dataset.index) {
      show(Number(button.dataset.index));
    } else if (action === "previous") {
      show(current - 1);
    } else if (action === "next") {
      show(current + 1);
    } else if (action === "close") {
      viewer.close();
    } else if (action === "info") {
      var hidden = viewer.classList.toggle("no-info");
      button.setAttribute("aria-pressed", String(!hidden));
    }
  });

  viewer.addEventListener("keydown", function (event) {
    if (event.target.tagName === "VIDEO") {
      return; // the arrows move inside the video
    }
    if (event.key === "ArrowLeft") {
      show(current - 1);
    } else if (event.key === "ArrowRight") {
      show(current + 1);
    }
  });

  var startX = null;
  media.addEventListener("touchstart", function (event) {
    startX = event.touches.length === 1 ? event.touches[0].clientX : null;
  }, { passive: true });
  media.addEventListener("touchend", function (event) {
    var moved = startX === null ? 0 : event.changedTouches[0].clientX - startX;
    startX = null;
    if (Math.abs(moved) > 60 && event.target.tagName !== "VIDEO") {
      show(current + (moved < 0 ? 1 : -1));
    }
  });

  viewer.addEventListener("close", function () {
    clear();
    if (links[current]) {
      links[current].focus();
    }
  });

  // Share and Delete, over the viewer.
  document.addEventListener("click", function (event) {
    var link = event.target.closest("a[data-sheet]");
    if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey) {
      return;
    }
    event.preventDefault();
    empty(sheetBody);
    sheet.showModal();
    load(link.getAttribute("href"), sheetBody);
  });

  sheet.addEventListener("click", function (event) {
    if (event.target.closest("[data-close]")) {
      sheet.close();
    }
  });

  sheet.addEventListener("close", function () {
    // Something was deleted or changed: the page behind shows the archive as it was.
    var changed = sheetBody.querySelector("[data-changed]");
    empty(sheetBody);
    if (changed) {
      window.location.reload();
    }
  });

  ["htmx:responseError", "htmx:sendError"].forEach(function (name) {
    document.addEventListener(name, function (event) {
      var target = event.detail.target || event.target;
      var text = document.createElement("p");
      text.className = "banner";
      text.setAttribute("role", "alert");
      text.textContent = NO_ANSWER;
      empty(target);
      target.appendChild(text);
    });
  });
})();
