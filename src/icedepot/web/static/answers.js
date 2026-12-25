// SPDX-License-Identifier: Apache-2.0
// Says at the top of a page that refreshes itself when IceDepot no longer answers it
// (specs/web-design). Without this, the page would keep the last thing it showed, such as an
// upload that seems to go on. The line goes away at the next good answer.
(function () {
  "use strict";

  var GONE =
    "IceDepot does not answer any more, so this page no longer changes. Start IceDepot again, then open this page from its new link.";
  var OLD =
    "This page is from before IceDepot was started again, so it no longer changes. Open this page from the new link.";
  var line = null;

  function say(text) {
    if (!line) {
      line = document.createElement("p");
      line.className = "banner no-answer";
      line.setAttribute("role", "alert");
      document.querySelector("main .page").prepend(line);
    }
    if (line.textContent !== text) {
      line.textContent = text;
    }
  }

  // Asked before any other script handles the event: the folder tree and the viewer keep it.
  document.addEventListener(
    "htmx:afterRequest",
    function (event) {
      var status = event.detail.xhr.status;
      if (status === 403) {
        say(OLD);
      } else if (status && line) {
        line.remove();
        line = null;
      }
    },
    true
  );
  document.addEventListener(
    "htmx:sendError",
    function () {
      say(GONE);
    },
    true
  );
})();
