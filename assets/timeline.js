const timeline = document.getElementById("x-timeline");
const profile = timeline.querySelector(".x-profile");
const container = timeline.querySelector(".timeline-widget");
const script = document.createElement("script");
script.async = true;
script.src = "https://platform.twitter.com/widgets.js";

async function showTimeline({ widgets }) {
  try {
    const frame = await widgets.createTimeline(
      { sourceType: "profile", screenName: profile.pathname.slice(1) },
      container,
      { lang: "ja", height: 300, chrome: "noheader nofooter noborders", dnt: true }
    );
    if (frame) timeline.classList.add("has-timeline");
    else container.replaceChildren();
  } catch {
    // The profile card also works when the widget cannot be displayed.
    container.replaceChildren();
  }
}

script.addEventListener("load", () => window.twttr?.ready?.(showTimeline));
document.head.append(script);
