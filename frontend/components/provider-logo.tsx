"use client";

import Image from "next/image";
import { useState } from "react";

type ProviderLogoProps = {
  src?: string | null;
  name: string;
  className?: string;
};

export function ProviderLogo({ src, name, className = "" }: ProviderLogoProps) {
  const [failed, setFailed] = useState(false);
  const fallback = name.trim().slice(0, 2).toUpperCase() || "↗";

  return <span className={`provider-logo ${className}`} aria-hidden="true">
    {src && !failed
      ? <Image src={src} alt="" width={40} height={40} unoptimized onError={() => setFailed(true)} />
      : <span className="provider-logo-fallback">{fallback}</span>}
  </span>;
}