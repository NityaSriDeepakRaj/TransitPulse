import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "TransitPulse Driver",
    short_name: "TP Driver",
    description: "BMTC Driver Console for assigned route, stop queues, boarding counts, and dispatch ack.",
    start_url: "/",
    display: "standalone",
    background_color: "#F6F7F9",
    theme_color: "#2F5D62",
  };
}

