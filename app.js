(function () {
  "use strict";

  var root = document.documentElement;
  var themeMeta = document.querySelector('meta[name="theme-color"]');
  var themeToggle = document.getElementById("theme-toggle");
  var darkQuery = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  var THEME_KEY = "zeyy-playground-theme";

  function readTheme() {
    try {
      var saved = localStorage.getItem(THEME_KEY);
      if (saved === "light" || saved === "dark") {
        return saved;
      }
    } catch (error) {}
    return darkQuery && darkQuery.matches ? "dark" : "light";
  }

  function applyTheme(theme, persist) {
    root.setAttribute("data-theme", theme);
    if (themeMeta) {
      themeMeta.setAttribute("content", theme === "dark" ? "#0D1724" : "#EDF3F9");
    }
    if (themeToggle) {
      var label = theme === "dark" ? "Switch to light mode" : "Switch to dark mode";
      themeToggle.setAttribute("aria-label", label);
      themeToggle.setAttribute("title", label);
    }
    if (persist) {
      try {
        localStorage.setItem(THEME_KEY, theme);
      } catch (error) {}
    }
  }

  applyTheme(readTheme(), false);

  if (themeToggle) {
    themeToggle.addEventListener("click", function () {
      var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      applyTheme(next, true);
    });
  }

  if (darkQuery) {
    var onSchemeChange = function (event) {
      var saved = null;
      try {
        saved = localStorage.getItem(THEME_KEY);
      } catch (error) {}
      if (saved !== "light" && saved !== "dark") {
        applyTheme(event.matches ? "dark" : "light", false);
      }
    };
    if (typeof darkQuery.addEventListener === "function") {
      darkQuery.addEventListener("change", onSchemeChange);
    } else if (typeof darkQuery.addListener === "function") {
      darkQuery.addListener(onSchemeChange);
    }
  }

  var galleryState = document.getElementById("gallery-state");
  var galleryGroups = document.getElementById("gallery-groups");
  var chapterNav = document.getElementById("chapter-nav");
  var videoList = document.getElementById("video-list");
  var heroCount = document.getElementById("hero-count");
  var loadingGalleryInner = galleryState ? galleryState.innerHTML : "";
  var loadingVideosInner = videoList ? videoList.innerHTML : "";

  var items = [];
  var itemsById = new Map();
  var groupTitles = new Map();
  var loadToken = 0;

  function pad2(value) {
    return String(value).padStart(2, "0");
  }

  function formatDuration(seconds) {
    var total = Math.max(0, Math.round(Number(seconds) || 0));
    var minutes = Math.floor(total / 60);
    var rest = total % 60;
    return pad2(minutes) + ":" + pad2(rest);
  }

  function formatSize(bytes) {
    var value = Number(bytes) || 0;
    if (value >= 1024 * 1024 * 1024) {
      return (value / (1024 * 1024 * 1024)).toLocaleString("en-US", { maximumFractionDigits: 1 }) + " GB";
    }
    return (value / (1024 * 1024)).toLocaleString("en-US", { maximumFractionDigits: 1, minimumFractionDigits: 1 }) + " MB";
  }

  function make(tag, className, text) {
    var node = document.createElement(tag);
    if (className) {
      node.className = className;
    }
    if (text !== undefined) {
      node.textContent = text;
    }
    return node;
  }

  function fillState(block, options) {
    block.innerHTML = "";
    var title = make("p", "state__title", options.title);
    block.appendChild(title);
    if (options.text) {
      block.appendChild(make("p", "state__text", options.text));
    }
    if (options.actionLabel && typeof options.onAction === "function") {
      var wrap = make("div", "state__action");
      var button = make("button", "btn btn--primary", options.actionLabel);
      button.type = "button";
      button.addEventListener("click", options.onAction);
      wrap.appendChild(button);
      block.appendChild(wrap);
    }
    block.hidden = false;
  }

  function setVideoState(className, options) {
    videoList.innerHTML = "";
    var block = make("div", "state " + className);
    fillState(block, options);
    videoList.appendChild(block);
  }

  function resetLoading() {
    if (galleryState) {
      galleryState.className = "state state--loading";
      galleryState.innerHTML = loadingGalleryInner;
      galleryState.hidden = false;
    }
    if (galleryGroups) {
      galleryGroups.innerHTML = "";
    }
    if (chapterNav) {
      chapterNav.innerHTML = "";
      chapterNav.hidden = true;
    }
    if (videoList) {
      videoList.innerHTML = loadingVideosInner;
    }
  }

  function showLoadError() {
    if (chapterNav) {
      chapterNav.hidden = true;
    }
    if (galleryState) {
      galleryState.className = "state state--error";
      fillState(galleryState, {
        title: "Screenshots failed to load.",
        text: "media.json could not be read. If you opened the page directly from a file, run it through a local server or GitHub Pages, then try again.",
        actionLabel: "Try again",
        onAction: loadMedia
      });
    }
    setVideoState("state--clips state--error", {
      title: "Clips failed to load.",
      text: "media.json could not be read. Check the file, then try again.",
      actionLabel: "Try again",
      onAction: loadMedia
    });
  }

  function createShotCard(item) {
    var button = make("button", "shot-card");
    button.type = "button";
    button.dataset.id = item.id;
    button.setAttribute("aria-label", "Enlarge " + item.title + ", screenshot " + item.number);

    var frame = make("span", "shot-card__frame");
    var image = document.createElement("img");
    image.className = "shot-card__img";
    image.src = item.thumb || item.src;
    image.alt = item.alt || item.title;
    image.width = Number(item.thumb_width) || 432;
    image.height = Number(item.thumb_height) || 912;
    image.loading = "lazy";
    image.decoding = "async";
    image.addEventListener("error", function () {
      if (button.dataset.broken === "true") {
        return;
      }
      button.dataset.broken = "true";
      image.hidden = true;
      frame.appendChild(make("span", "shot-card__fallback", "Preview unavailable. Open to try the full image."));
    });
    frame.appendChild(image);

    var meta = make("span", "shot-card__meta");
    meta.appendChild(make("span", "shot-card__num", item.number));
    meta.appendChild(make("span", "shot-card__title", item.title));
    button.appendChild(frame);
    button.appendChild(meta);

    button.addEventListener("click", function () {
      openLightbox(item.id, button);
    });
    return button;
  }

  function createClip(item) {
    var article = make("article", "clip");
    article.dataset.id = item.id;

    var frame = make("div", "clip__frame");
    var video = document.createElement("video");
    video.className = "clip__video";
    video.controls = true;
    video.playsInline = true;
    video.setAttribute("playsinline", "");
    video.preload = "metadata";
    video.poster = item.poster || "";
    video.width = Number(item.width) || 1920;
    video.height = Number(item.height) || 864;
    video.src = item.src;
    video.setAttribute("aria-label", "Play clip " + item.title);
    if (item.width && item.height) {
      video.style.aspectRatio = item.width + " / " + item.height;
    }
    video.appendChild(document.createTextNode("This browser cannot play the clip. "));
    var fallbackLink = make("a", "", "Download MP4 file");
    fallbackLink.href = item.src;
    fallbackLink.setAttribute("download", "");
    video.appendChild(fallbackLink);
    video.appendChild(document.createTextNode("."));
    video.addEventListener("error", function () {
      if (article.querySelector(".clip__error")) {
        return;
      }
      var note = make("p", "clip__error");
      note.setAttribute("role", "status");
      note.appendChild(document.createTextNode("This clip cannot play in this browser. Try another browser or "));
      var link = make("a", "", "download the MP4 file");
      link.href = item.src;
      link.setAttribute("download", "");
      note.appendChild(link);
      note.appendChild(document.createTextNode("."));
      frame.insertAdjacentElement("afterend", note);
    });
    frame.appendChild(video);

    var body = make("div", "clip__body");
    var topline = make("div", "clip__topline");
    topline.appendChild(make("span", "clip__num", "Clip " + item.number));
    var durationText = formatDuration(item.duration);
    if (item.bytes) {
      durationText += " · " + formatSize(item.bytes);
    }
    topline.appendChild(make("span", "clip__duration", durationText));
    body.appendChild(topline);
    body.appendChild(make("h3", "clip__title", item.title));
    if (item.description) {
      body.appendChild(make("p", "clip__desc", item.description));
    }
    var openButton = make("button", "clip__open", "Open in preview");
    openButton.type = "button";
    openButton.setAttribute("aria-label", "Open clip " + item.title + " in preview");
    openButton.addEventListener("click", function () {
      openLightbox(item.id, openButton);
    });
    body.appendChild(openButton);

    article.appendChild(frame);
    article.appendChild(body);
    return article;
  }

  function buildSite(data) {
    var site = data && typeof data.site === "object" && data.site ? data.site : {};
    var rawItems = data && Array.isArray(data.items) ? data.items : [];
    var rawGroups = Array.isArray(site.groups) ? site.groups : [];

    items = rawItems.filter(function (item) {
      return item && (item.type === "image" || item.type === "video") && item.id && item.title && item.src;
    });
    itemsById = new Map();
    items.forEach(function (item, index) {
      itemsById.set(item.id, item);
      item._order = index;
    });

    groupTitles = new Map();
    var grouped = new Map();
    rawGroups.forEach(function (group) {
      if (group && group.id) {
        groupTitles.set(group.id, group.title || "Section");
        grouped.set(group.id, []);
      }
    });

    var unknown = [];
    items.forEach(function (item) {
      if (grouped.has(item.group)) {
        grouped.get(item.group).push(item);
      } else if (item.type === "image") {
        unknown.push(item);
      }
    });

    var groups = rawGroups.filter(function (group) {
      return group && group.id && grouped.has(group.id);
    });
    if (unknown.length) {
      var fallbackId = "other";
      groups = groups.concat([{ id: fallbackId, index: pad2(groups.length + 1), title: "Other", note: "Files outside the main groups." }]);
      grouped.set(fallbackId, unknown);
      groupTitles.set(fallbackId, "Other");
    }

    var imageItems = items.filter(function (item) {
      return item.type === "image";
    });
    var videoItems = items.filter(function (item) {
      return item.type === "video";
    });

    document.title = (site.title || "Zeyy Playground") + " | ROM Screenshots";
    if (heroCount) {
      heroCount.textContent = imageItems.length + " screens, " + videoItems.length + " clips";
    }

    if (galleryState) {
      galleryState.hidden = true;
    }
    if (galleryGroups) {
      galleryGroups.innerHTML = "";
    }
    if (chapterNav) {
      chapterNav.innerHTML = "";
    }
    if (videoList) {
      videoList.innerHTML = "";
    }

    if (!items.length) {
      galleryState.className = "state state--error";
      fillState(galleryState, {
        title: "No screenshots in the archive yet.",
        text: "media.json has no items yet. Add image items with their files, then reload the page.",
        actionLabel: "Reload page",
        onAction: function () {
          window.location.reload();
        }
      });
      setVideoState("state--clips", {
        title: "No clips in the archive yet.",
        text: "media.json has no video items yet. Add a clip, then reload the page.",
        actionLabel: "Reload page",
        onAction: function () {
          window.location.reload();
        }
      });
      return;
    }

    var chapterFrag = document.createDocumentFragment();
    var galleryFrag = document.createDocumentFragment();
    var groupCount = 0;

    groups.forEach(function (group) {
      var groupItems = (grouped.get(group.id) || []).filter(function (item) {
        return item.type === "image";
      });
      if (!groupItems.length) {
        return;
      }
      groupCount += 1;
      var targetId = "group-" + String(group.id).replace(/[^a-zA-Z0-9_-]/g, "-");

      var link = make("a");
      link.href = "#" + targetId;
      link.appendChild(make("span", "chapter-nav__num", group.index || pad2(groupCount)));
      link.appendChild(document.createTextNode(group.title || "Section"));
      chapterFrag.appendChild(link);

      var section = make("section", "group group--" + String(group.id).replace(/[^a-zA-Z0-9_-]/g, "-"));
      section.id = targetId;
      section.dataset.count = String(groupItems.length);
      var titleId = targetId + "-title";
      section.setAttribute("aria-labelledby", titleId);

      var head = make("div", "group__head");
      head.appendChild(make("span", "group__index", group.index || pad2(groupCount)));
      var headText = make("div", "group__head-text");
      var heading = make("h3", "group__title", group.title || "Section");
      heading.id = titleId;
      headText.appendChild(heading);
      if (group.note) {
        headText.appendChild(make("p", "group__note", group.note));
      }
      head.appendChild(headText);
      section.appendChild(head);

      var grid = make("div", "shot-grid");
      groupItems.forEach(function (item) {
        grid.appendChild(createShotCard(item));
      });
      section.appendChild(grid);
      galleryFrag.appendChild(section);
    });

    if (chapterNav) {
      chapterNav.appendChild(chapterFrag);
      chapterNav.hidden = groupCount === 0;
    }
    if (galleryGroups) {
      if (groupCount === 0) {
        galleryState.className = "state";
        fillState(galleryState, {
          title: "No screenshots in the archive yet.",
          text: "media.json has no image items yet. Add screenshots, then reload the page.",
          actionLabel: "Reload page",
          onAction: function () {
            window.location.reload();
          }
        });
      } else {
        galleryGroups.appendChild(galleryFrag);
      }
    }

    if (!videoItems.length) {
      setVideoState("state--clips", {
        title: "No clips in the archive yet.",
        text: "media.json has no video items yet. Add a clip, then reload the page.",
        actionLabel: "Reload page",
        onAction: function () {
          window.location.reload();
        }
      });
    } else {
      var clipsFrag = document.createDocumentFragment();
      videoItems.forEach(function (item) {
        clipsFrag.appendChild(createClip(item));
      });
      videoList.appendChild(clipsFrag);
    }
  }

  function loadMedia() {
    var token = ++loadToken;
    resetLoading();
    fetch("media.json", { cache: "no-store" })
      .then(function (response) {
        if (!response.ok) {
          throw new Error("HTTP " + response.status);
        }
        return response.json();
      })
      .then(function (data) {
        if (token !== loadToken) {
          return;
        }
        buildSite(data);
      })
      .catch(function () {
        if (token !== loadToken) {
          return;
        }
        showLoadError();
      });
  }

  // lightbox
  var lightbox = document.getElementById("lightbox");
  var lbCanvas = document.getElementById("lightbox-canvas");
  var lbImg = document.getElementById("lightbox-img");
  var lbTitle = document.getElementById("lightbox-title");
  var lbCounter = document.getElementById("lightbox-counter");
  var lbGroup = document.getElementById("lightbox-group");
  var lbStatus = document.getElementById("lightbox-status");
  var lbAnnounce = document.getElementById("lightbox-announce");
  var lbPrev = document.getElementById("lightbox-prev");
  var lbNext = document.getElementById("lightbox-next");
  var lbClose = document.getElementById("lightbox-close");

  var lbVideo = document.createElement("video");
  lbVideo.className = "lightbox__video";
  lbVideo.id = "lightbox-video";
  lbVideo.controls = true;
  lbVideo.playsInline = true;
  lbVideo.setAttribute("playsinline", "");
  lbVideo.preload = "metadata";
  lbVideo.hidden = true;
  if (lbCanvas && lbStatus) {
    lbCanvas.insertBefore(lbVideo, lbStatus);
  }

  var currentId = null;
  var lastTrigger = null;
  var renderToken = 0;
  var swipe = null;

  function currentItem() {
    return currentId ? itemsById.get(currentId) : null;
  }

  function currentIndex() {
    var item = currentItem();
    return item ? item._order : -1;
  }

  function setStatus(message) {
    if (!lbStatus) {
      return;
    }
    if (message) {
      lbStatus.textContent = message;
      lbStatus.hidden = false;
    } else {
      lbStatus.textContent = "";
      lbStatus.hidden = true;
    }
  }

  function groupLabelFor(item) {
    if (item.type === "video") {
      return "Clips";
    }
    return groupTitles.get(item.group) || "Screens";
  }

  function finishImage(token) {
    if (token !== renderToken) {
      return;
    }
    lbCanvas.classList.remove("is-switching", "is-error");
    setStatus(null);
  }

  function showItem(index) {
    if (!lightbox || !lbCanvas || !items.length) {
      return;
    }
    var count = items.length;
    index = ((index % count) + count) % count;
    var item = items[index];
    currentId = item.id;
    var token = ++renderToken;

    lbTitle.textContent = item.title;
    lbCounter.textContent = pad2(index + 1) + " / " + pad2(count);
    lbGroup.textContent = groupLabelFor(item);
    lbCanvas.classList.remove("is-error");
    lbAnnounce.textContent = (item.type === "video" ? "Clip " : "Screenshot ") + (index + 1) + " of " + count + ": " + item.title;

    if (item.type === "video") {
      lbImg.onload = null;
      lbImg.onerror = null;
      lbImg.hidden = true;
      lbCanvas.classList.remove("is-switching");
      lbVideo.pause();
      lbVideo.hidden = false;
      lbVideo.poster = item.poster || "";
      lbVideo.width = Number(item.width) || 1920;
      lbVideo.height = Number(item.height) || 864;
      lbVideo.setAttribute("aria-label", "Play clip " + item.title);

      var clearVideoStatus = function () {
        if (token === renderToken) {
          setStatus(null);
        }
      };
      lbVideo.onloadeddata = clearVideoStatus;
      lbVideo.onloadedmetadata = clearVideoStatus;
      lbVideo.oncanplay = clearVideoStatus;
      lbVideo.onerror = function () {
        if (token !== renderToken) {
          return;
        }
        setStatus("This clip cannot play in this browser. Try another browser or open the MP4 file directly.");
      };
      setStatus("Loading clip...");
      lbVideo.src = item.src;
      lbVideo.load();
      return;
    }

    lbVideo.pause();
    lbVideo.hidden = true;
    lbVideo.onloadeddata = null;
    lbVideo.onloadedmetadata = null;
    lbVideo.oncanplay = null;
    lbVideo.onerror = null;

    lbImg.hidden = false;
    lbImg.width = Number(item.width) || 1152;
    lbImg.height = Number(item.height) || 2560;
    lbImg.alt = item.alt || item.title;
    lbCanvas.classList.add("is-switching");
    setStatus(null);

    lbImg.onload = function () {
      finishImage(token);
    };
    lbImg.onerror = function () {
      if (token !== renderToken) {
        return;
      }
      lbCanvas.classList.remove("is-switching");
      lbCanvas.classList.add("is-error");
      setStatus("The image could not be loaded. Check your connection, then pick another screenshot or reload the page.");
    };
    lbImg.src = item.src;
    if (lbImg.complete && lbImg.naturalWidth > 0) {
      window.requestAnimationFrame(function () {
        window.requestAnimationFrame(function () {
          finishImage(token);
        });
      });
    }
  }

  function step(delta) {
    var index = currentIndex();
    if (index < 0 || !items.length) {
      return;
    }
    showItem(index + delta);
  }

  function openLightbox(id, trigger) {
    var item = itemsById.get(id);
    if (!item || !lightbox) {
      return;
    }
    lastTrigger = trigger || null;
    if (!lightbox.open) {
      if (typeof lightbox.showModal === "function") {
        lightbox.showModal();
      } else {
        lightbox.setAttribute("open", "");
      }
    }
    document.body.classList.add("lightbox-open");
    lbPrev.setAttribute("aria-label", "Previous item");
    lbNext.setAttribute("aria-label", "Next item");
    showItem(item._order);
    if (lbClose) {
      lbClose.focus();
    }
  }

  function closeLightbox() {
    if (!lightbox) {
      return;
    }
    if (typeof lightbox.close === "function" && lightbox.open) {
      lightbox.close();
    } else {
      lightbox.removeAttribute("open");
      lightbox.dispatchEvent(new Event("close"));
    }
  }

  function getFocusable() {
    return Array.prototype.filter.call(
      lightbox.querySelectorAll("button:not([disabled]), video:not([hidden]), a[href]"),
      function (element) {
        return element.getClientRects().length > 0;
      }
    );
  }

  if (lightbox) {
    lbPrev.addEventListener("click", function () {
      step(-1);
    });
    lbNext.addEventListener("click", function () {
      step(1);
    });
    lbClose.addEventListener("click", closeLightbox);

    lightbox.addEventListener("cancel", function (event) {
      event.preventDefault();
      closeLightbox();
    });

    lightbox.addEventListener("click", function (event) {
      if (event.target === lightbox) {
        closeLightbox();
      }
    });

    lightbox.addEventListener("close", function () {
      document.body.classList.remove("lightbox-open");
      renderToken += 1;
      swipe = null;
      lbCanvas.classList.remove("is-switching", "is-error");
      setStatus(null);

      lbImg.onload = null;
      lbImg.onerror = null;
      lbImg.removeAttribute("src");

      lbVideo.pause();
      lbVideo.onloadeddata = null;
      lbVideo.onloadedmetadata = null;
      lbVideo.oncanplay = null;
      lbVideo.onerror = null;
      lbVideo.removeAttribute("src");
      lbVideo.load();

      currentId = null;
      var target = lastTrigger;
      lastTrigger = null;
      if (target && document.contains(target)) {
        target.focus({ preventScroll: true });
      }
    });

    lbCanvas.addEventListener("pointerdown", function (event) {
      if (!lightbox.open) {
        return;
      }
      if (event.pointerType === "mouse" && event.button !== 0) {
        return;
      }
      if (event.target.closest && event.target.closest("video")) {
        return;
      }
      swipe = { id: event.pointerId, x: event.clientX, y: event.clientY };
    });

    lbCanvas.addEventListener("pointerup", function (event) {
      if (!swipe || swipe.id !== event.pointerId) {
        return;
      }
      var dx = event.clientX - swipe.x;
      var dy = event.clientY - swipe.y;
      swipe = null;
      if (Math.abs(dx) < 46 || Math.abs(dx) < Math.abs(dy) * 1.2) {
        return;
      }
      step(dx < 0 ? 1 : -1);
    });

    lbCanvas.addEventListener("pointercancel", function () {
      swipe = null;
    });

    document.addEventListener("keydown", function (event) {
      if (!lightbox.open) {
        return;
      }
      if (event.key === "Escape") {
        event.preventDefault();
        closeLightbox();
        return;
      }
      if (event.key === "Tab") {
        var focusable = getFocusable();
        if (!focusable.length) {
          event.preventDefault();
          return;
        }
        var first = focusable[0];
        var last = focusable[focusable.length - 1];
        var active = document.activeElement;
        if (event.shiftKey) {
          if (active === first || !lightbox.contains(active)) {
            event.preventDefault();
            last.focus();
          }
        } else if (active === last || !lightbox.contains(active)) {
          event.preventDefault();
          first.focus();
        }
        return;
      }
      if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
        if (event.target === lbVideo || event.altKey || event.ctrlKey || event.metaKey) {
          return;
        }
        event.preventDefault();
        step(event.key === "ArrowRight" ? 1 : -1);
      }
    });
  }

  loadMedia();
})();
