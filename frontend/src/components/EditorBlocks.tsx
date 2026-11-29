import { useEffect, useState } from "react";
import { fetchPublishedMiniAppConfig, type PublishedBlock } from "../api/adminEnriched";
import { Card } from "./Card";

let configPromise: Promise<Record<string, PublishedBlock[]>> | null = null;

function loadConfig() {
  if (!configPromise) {
    configPromise = fetchPublishedMiniAppConfig()
      .then(({ screens }) => Object.fromEntries(screens.map((s) => [s.key, s.blocks])))
      .catch(() => {
        configPromise = null;
        return {};
      });
  }
  return configPromise;
}

function safeLink(link: string): string | null {
  return /^(#\/|\/|https:\/\/|http:\/\/)/.test(link) ? link : null;
}

/** Renders blocks published from the admin Mini App editor for one participant screen. */
export function EditorBlocks({ screen }: { screen: string }) {
  const [blocks, setBlocks] = useState<PublishedBlock[]>([]);

  useEffect(() => {
    let cancelled = false;
    void loadConfig().then((byScreen) => {
      if (cancelled) return;
      const list = (byScreen[screen] ?? [])
        .filter((b) => b.visible && b.customized)
        .sort((a, b) => a.order - b.order);
      setBlocks(list);
    });
    return () => {
      cancelled = true;
    };
  }, [screen]);

  if (blocks.length === 0) return null;
  return (
    <div data-testid={`editor-blocks-${screen}`} style={{ display: "flex", flexDirection: "column", gap: "0.6rem", minWidth: 0 }}>
      {blocks.map((b) => {
        const link = safeLink(b.cta_link);
        const image = safeLink(b.image_url);
        return (
          <Card key={b.id}>
            {image && <img src={image} alt="" style={{ width: "100%", borderRadius: "0.75rem", marginBottom: "0.5rem" }} />}
            {b.title && <strong>{b.title}</strong>}
            {b.subtitle && <p style={{ margin: "0.25rem 0 0", color: "var(--era-text-muted)" }}>{b.subtitle}</p>}
            {b.body && <p style={{ margin: "0.35rem 0 0", whiteSpace: "pre-wrap" }}>{b.body}</p>}
            {link && b.cta_label && (
              <a href={link} style={{ display: "inline-block", marginTop: "0.5rem", fontWeight: 700 }}>
                {b.cta_label}
              </a>
            )}
          </Card>
        );
      })}
    </div>
  );
}
