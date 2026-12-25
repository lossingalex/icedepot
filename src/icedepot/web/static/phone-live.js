// SPDX-License-Identifier: Apache-2.0
// Says on the page of a sending when the computer does not answer any more (specs/phone-access).
// Without this, the page would keep the last thing it showed, such as an upload that seems to go
// on. The line goes away with the next answer.
(function () {
  "use strict";

  function gone(event) {
    document.getElementById("no-answer").hidden = event.type === "htmx:afterRequest";
  }

  document.addEventListener("htmx:sendError", gone);
  document.addEventListener("htmx:timeout", gone);
  document.addEventListener("htmx:afterRequest", function (event) {
    if (event.detail.xhr.status) {
      gone(event);
    }
  });
  document.addEventListener("htmx:beforeSwap", function (event) {
    if (event.detail.xhr.status === 401) {
      event.detail.shouldSwap = false;
      window.location.assign("/sign-in"); // IceDepot was started again, or the access was off
    }
  });
})();
