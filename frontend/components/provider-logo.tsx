"use client";

import Image from "next/image";
import { useState } from "react";

type ProviderLogoProps = {
  src?: string | null;
  name: string;
  className?: string;
};

const brandLogos: { names: string[]; slug: string; color: string }[] = [
  { names: ["slack"], slug: "slack", color: "4A154B" },
  { names: ["gmail", "google mail"], slug: "gmail", color: "EA4335" },
  { names: ["google sheets", "google sheet"], slug: "googlesheets", color: "34A853" },
  { names: ["openai"], slug: "openai", color: "111111" },
  { names: ["notion"], slug: "notion", color: "111111" },
  { names: ["airtable"], slug: "airtable", color: "18BFFF" },
  { names: ["stripe"], slug: "stripe", color: "635BFF" },
  { names: ["postgres", "postgresql"], slug: "postgresql", color: "4169E1" },
  { names: ["discord"], slug: "discord", color: "5865F2" },
  { names: ["telegram"], slug: "telegram", color: "26A5E4" },
];

export function ProviderLogo({ src, name, className = "" }: ProviderLogoProps) {
  const [primaryFailed, setPrimaryFailed] = useState(false);
  const [brandFallbackFailed, setBrandFallbackFailed] = useState(false);
  const normalizedName = name.trim().toLowerCase();
  const brand = brandLogos.find((item) => item.names.some((brandName) => normalizedName.includes(brandName)));
  const brandFallback = brand ? `https://cdn.simpleicons.org/${brand.slug}/${brand.color}` : null;
  const imageSource = src && !primaryFailed ? src : brandFallback && !brandFallbackFailed ? brandFallback : null;
  const fallback = name.trim().slice(0, 2).toUpperCase() || "↗";

  return <span className={`provider-logo ${className}`} aria-hidden="true">
    {imageSource
      ? <Image src={imageSource} alt="" width={40} height={40} unoptimized onError={() => {
        if (imageSource === src) setPrimaryFailed(true);
        else setBrandFallbackFailed(true);
      }} />
      : <span className="provider-logo-fallback">{fallback}</span>}
  </span>;
}