"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, useEffect } from "react";
import { ChevronDown, Menu, X, ArrowUpRight } from "lucide-react";
import { sections, live } from "./data";
import type { Catalog } from "./data";
export function Header({ groups }: { groups: Catalog["groups"] }) {
  const [open, set] = useState(""),
    [mobile, toggle] = useState(false);
  const path = usePathname();
  useEffect(() => {
    set("");
    toggle(false);
  }, [path]);
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const update = () => setScrolled(window.scrollY > 24);
    update();
    window.addEventListener("scroll", update, { passive: true });
    return () => window.removeEventListener("scroll", update);
  }, [path]);
  return (
    <header
      className={"mast overlayNav" + (scrolled || mobile ? " solidNav" : "")}
      onMouseLeave={() => set("")}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) set("");
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          set("");
          toggle(false);
        }
      }}
    >
      <div className="navwrap">
        <Link href="/en" aria-label="TixTransfer home">
          <img className="brand" src="/tixtransfer.png" alt="TixTransfer" />
        </Link>
        <nav className={mobile ? "opened" : ""}>
          {Object.entries(sections).map(([k, label]) => (
            <div
              key={k}
              onMouseEnter={() => {
                if (matchMedia("(hover:hover)").matches) set(k);
              }}
            >
              <button
                aria-expanded={open === k}
                onClick={() => set(open === k ? "" : k)}
              >
                {label}
                <ChevronDown size={12} />
              </button>
              {open === k && (
                <div className="mega">
                  {groups[k].filter(e => e.name.trim()).slice(0, 8).map((e) => (
                    <Link key={e.path} href={"/en/" + e.path}>
                      {e.name}
                    </Link>
                  ))}
                  <Link className="all" href={"/en/" + k}>
                    View all {label.toLowerCase()} →
                  </Link>
                </div>
              )}
            </div>
          ))}
        </nav>
        <a className="utility" href={live + "/faq"}>
          Help
        </a>
        <Link className="navcta" href="/en/events">
          Find tickets <ArrowUpRight size={15} />
        </Link>
        <button
          className="hamb"
          aria-label="Navigation menu"
          aria-expanded={mobile}
          onClick={() => toggle(!mobile)}
        >
          {mobile ? <X /> : <Menu />}
        </button>
      </div>
    </header>
  );
}
export function Footer() {
  return (
    <footer>
      <div className="foot wrap">
        <div>
          <Link href="/en">
            <img className="brand" alt="TixTransfer" src="/tixtransfer.png" />
          </Link>
          <p>Football, concerts and live events.</p>
        </div>
        <div>
          <h3>Explore</h3>
          {Object.entries(sections).map(([k, l]) => (
            <Link key={k} href={"/en/" + k}>
              {l}
            </Link>
          ))}
        </div>
        <div>
          <h3>Support</h3>
          {[
            ["Help centre", "faq"],
            ["Contact us", "contact-us"],
            ["About TixTransfer", "about-us"],
          ].map(([l, k]) => (
            <a key={k} href={live + "/" + k}>
              {l}
            </a>
          ))}
        </div>
        <div>
          <h3>Legal</h3>
          <a href={live + "/terms-and-conditions"}>Terms and conditions</a>
          <a href={live + "/legal-privacy-policy"}>Privacy policy</a>
        </div>
      </div>
    </footer>
  );
}
