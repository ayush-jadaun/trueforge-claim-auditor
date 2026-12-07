import "./globals.css";

export const metadata = {
  title: "Claim Auditor · TrueForge",
  description: "Audit a health-insurance claim settlement with a TrueForge agent. Synthetic data only.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
