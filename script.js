const menuToggle = document.querySelector(".menu-toggle");
const siteNav = document.querySelector(".site-nav");

const ticker = document.querySelector(".ticker");
const tickerTrack = document.querySelector(".ticker-track");
const tickerTemplate = tickerTrack.querySelector(".ticker-group");
let tickerResizeFrame;

function fillTicker() {
  const tickerWidth = ticker.clientWidth;
  const group = tickerTemplate.cloneNode(true);
  const items = Array.from(tickerTemplate.children);

  tickerTrack.replaceChildren(group);

  while (group.getBoundingClientRect().width < tickerWidth) {
    items.forEach((item) => group.appendChild(item.cloneNode(true)));
  }

  tickerTrack.appendChild(group.cloneNode(true));
}

fillTicker();
window.addEventListener("resize", () => {
  cancelAnimationFrame(tickerResizeFrame);
  tickerResizeFrame = requestAnimationFrame(fillTicker);
});

menuToggle.addEventListener("click", () => {
  const isOpen = menuToggle.getAttribute("aria-expanded") === "true";
  menuToggle.setAttribute("aria-expanded", String(!isOpen));
  menuToggle.setAttribute("aria-label", isOpen ? "Відкрити меню" : "Закрити меню");
  siteNav.classList.toggle("is-open", !isOpen);
});

siteNav.querySelectorAll("a").forEach((link) => {
  link.addEventListener("click", () => {
    menuToggle.setAttribute("aria-expanded", "false");
    menuToggle.setAttribute("aria-label", "Відкрити меню");
    siteNav.classList.remove("is-open");
  });
});

const stages = {
  easy: {
    title: "MIDNIGHT GRID",
    meta: "8 × 4 БЛОКИ",
    speed: "ШВИДКІСТЬ 6.4",
    number: "01",
  },
  mid: {
    title: "CYBER HORIZON",
    meta: "9 × 5 БЛОКІВ",
    speed: "ШВИДКІСТЬ 8.0",
    number: "02",
  },
  hard: {
    title: "NEON OVERDRIVE",
    meta: "10 × 5 БЛОКІВ",
    speed: "ШВИДКІСТЬ 9.8",
    number: "03",
  },
};

const stageTabs = document.querySelectorAll(".stage-tab");
const stageTitle = document.querySelector(".stage-title");
const stageMeta = document.querySelector(".stage-meta");
const stagePanel = document.querySelector(".stage-details");
const artStageNumber = document.querySelector(".art-stage-number");
const stageArtTitle = document.querySelector(".stage-art-title");

stageTabs.forEach((tab) => {
  tab.tabIndex = tab.getAttribute("aria-selected") === "true" ? 0 : -1;
});

stageTabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    const stage = stages[tab.dataset.stage];
    if (!stage) return;

    stageTabs.forEach((stageTab) => {
      const selected = stageTab === tab;
      stageTab.classList.toggle("is-active", selected);
      stageTab.setAttribute("aria-selected", String(selected));
      stageTab.tabIndex = selected ? 0 : -1;
    });

    stagePanel.setAttribute("aria-labelledby", tab.id);
    stageTitle.textContent = stage.title;
    stageMeta.replaceChildren(
      document.createTextNode(stage.meta),
      Object.assign(document.createElement("span"), { textContent: " · " }),
      document.createTextNode(stage.speed),
    );
    artStageNumber.textContent = stage.number;
    const [firstWord, ...remainingWords] = stage.title.split(" ");
    stageArtTitle.replaceChildren(
      document.createTextNode(firstWord),
      document.createElement("br"),
      document.createTextNode(remainingWords.join(" ")),
    );
  });
});

stageTabs.forEach((tab, index) => {
  tab.addEventListener("keydown", (event) => {
    let nextIndex = index;
    if (event.key === "ArrowRight") nextIndex = (index + 1) % stageTabs.length;
    if (event.key === "ArrowLeft") nextIndex = (index - 1 + stageTabs.length) % stageTabs.length;
    if (nextIndex !== index) {
      event.preventDefault();
      stageTabs[nextIndex].focus();
      stageTabs[nextIndex].click();
    }
  });
});

const revealObserver = new IntersectionObserver((entries, observer) => {
  entries.forEach((entry) => {
    if (entry.isIntersecting) {
      entry.target.classList.add("is-visible");
      observer.unobserve(entry.target);
    }
  });
}, { threshold: 0.12 });

document.querySelectorAll(".reveal").forEach((element) => revealObserver.observe(element));
