import type { Metadata } from "next";

import { PaddleReturnPanel } from "./paddle-return-panel";

export const metadata: Metadata = {
  title: "Secure checkout",
  robots: { index: false, follow: false },
};

export default function CheckoutReturnPage() {
  return <PaddleReturnPanel />;
}