import "./globals.css";
import Header from "@/Components/Header";

export const metadata = {
  title: "MirajTutor",
  description: "A voice-first AI tutor for personalized learning.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="antialiased">
        <Header />
        {children}
      </body>
    </html>
  );
}
