// SPDX-License-Identifier: Apache-2.0
// IceDepot lightbox (specs/archive-browsing): opens a grid tile in a dialog over the page.
// A photo shows its largest stored still; a video plays its preview clip, else its poster.
// A Live Photo shows its still with the clip of its video ready to play from it.
// Without this script each tile is a plain link to the preview, so the page works anyway.
(function () {
  "use strict";

  function start(grid) {
    var dialog = grid.parentNode.querySelector("dialog.lightbox");
    if (!dialog || typeof dialog.showModal !== "function") {
      return;
    }
    var links = Array.prototype.slice.call(grid.querySelectorAll("a[data-still]"));
    var body = dialog.querySelector(".lightbox-body");
    var caption = dialog.querySelector(".lightbox-caption");
    var current = -1;

    function clear() {
      var video = body.querySelector("video");
      if (video) {
        video.pause();
      }
      while (body.firstChild) {
        body.removeChild(body.firstChild);
      }
    }

    function show(index) {
      if (index < 0 || index >= links.length) {
        return;
      }
      current = index;
      var link = links[index];
      clear();
      var element;
      if (link.dataset.clip) {
        element = document.createElement("video");
        element.src = link.dataset.clip;
        element.poster = link.dataset.still;
        element.controls = true;
        element.autoplay = true;
        element.playsInline = true;
      } else if (link.dataset.motion) {
        element = document.createElement("video");
        element.src = link.dataset.motion;
        element.poster = link.dataset.still;
        element.controls = true;
        element.playsInline = true;
        element.preload = "none";
      } else {
        element = document.createElement("img");
        element.src = link.dataset.still;
        element.alt = link.dataset.name || "";
      }
      body.appendChild(element);
      caption.textContent = link.dataset.detail || link.dataset.name || "";
      var share = dialog.querySelector("[data-share-link]");
      if (share && link.dataset.share) {
        share.href = link.dataset.share;
      }
      var remove = dialog.querySelector("[data-delete-link]");
      if (remove && link.dataset.delete) {
        remove.href = link.dataset.delete;
      }
      dialog.querySelector('[data-action="previous"]').disabled = index === 0;
      dialog.querySelector('[data-action="next"]').disabled = index === links.length - 1;
      if (!dialog.open) {
        dialog.showModal();
      }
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

    dialog.addEventListener("click", function (event) {
      var action = event.target.dataset ? event.target.dataset.action : null;
      if (action === "previous") {
        show(current - 1);
      } else if (action === "next") {
        show(current + 1);
      } else if (action === "close" || event.target === dialog) {
        dialog.close();
      }
    });

    dialog.addEventListener("keydown", function (event) {
      if (event.key === "ArrowLeft") {
        show(current - 1);
      } else if (event.key === "ArrowRight") {
        show(current + 1);
      }
    });

    dialog.addEventListener("close", function () {
      clear();
      if (current >= 0 && links[current]) {
        links[current].focus();
      }
    });
  }

  Array.prototype.forEach.call(document.querySelectorAll("[data-lightbox]"), start);
})();
