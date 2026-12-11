(function () {
  var pre = document.getElementById("screen");
  var video = document.getElementById("v");
  var last = -1;

  function tick() {
    var i = Math.min(Math.floor(video.currentTime * window.FPS), window.FRAMES.length - 1);
    if (i !== last && i >= 0) {
      pre.textContent = window.FRAMES[i];
      last = i;
    }
    requestAnimationFrame(tick);
  }

  pre.textContent = window.FRAMES[0] || "";
  requestAnimationFrame(tick);
})();
