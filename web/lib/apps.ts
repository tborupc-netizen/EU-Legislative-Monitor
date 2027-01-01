/**
 * Søsterapplikationerne i app-skifteren øverst i sidebjælken.
 *
 * Skifteren er rene links: ingen fælles login, cookies eller anden
 * integration mellem applikationerne. URL'erne kan overstyres pr. miljø
 * (fx så et preview peger på et andet preview), ellers bruges produktion.
 */
export type AppKey = "hvemsigereu" | "nexteu" | "trackeu" | "eutemplate";

export type AppLink = { key: AppKey; name: string; description: string; url: string };

export const CURRENT_APP: AppKey = "trackeu";

export const DEFAULT_APP_URLS: Record<AppKey, string> = {
  hvemsigereu: "https://hvemsigereu.vercel.app/",
  nexteu: "https://nexteu.vercel.app/",
  trackeu: "https://trackeu.vercel.app/",
  eutemplate: "https://eu-template.vercel.app/"
};

export function getApps(): AppLink[] {
  return [
    {
      key: "hvemsigereu",
      name: "HvemSigerEU",
      description: "Folketinget og EU-Parlamentet",
      url: process.env.NEXT_PUBLIC_HVEMSIGEREU_URL || DEFAULT_APP_URLS.hvemsigereu
    },
    {
      key: "nexteu",
      name: "NextEU",
      description: "Kommende EU-lovgivning",
      url: process.env.NEXT_PUBLIC_NEXTEU_URL || DEFAULT_APP_URLS.nexteu
    },
    {
      key: "trackeu",
      name: "TrackEU",
      description: "Lovgivningsarbejdet i Rådet",
      url: process.env.NEXT_PUBLIC_TRACKEU_URL || DEFAULT_APP_URLS.trackeu
    },
    {
      key: "eutemplate",
      name: "EUtemplate",
      description: "Kommenterede dagsordener",
      url: process.env.NEXT_PUBLIC_EUTEMPLATE_URL || DEFAULT_APP_URLS.eutemplate
    }
  ];
}
