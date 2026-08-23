import "./globals.css";

export const metadata = {
  title: "Slash Registry — Commons Vouch",
  description: "Who took the most slashes, and who spent theirs hunting. Look up any account, live.",
  openGraph: {
    title: "Slash Registry — Commons Vouch",
    description: "Who took the most slashes, and who spent theirs hunting. Look up any account.",
  },
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
