import Hero from "@/components/Hero";
import Navbar from "@/components/Navbar";


export default function Home() {
  return (
    <>
    <div className="pageparent">
      <div className="fullpagecontainer">
        <Navbar/>
        <Hero/>
        <p style={{ marginTop: "1.5rem", fontSize: "14px" }}>
          <a href="/sectors" style={{ color: "#2563EB", fontWeight: 600 }}>
            Open the eleven-sector dashboard →
          </a>
        </p>
      </div>
      
    </div>
    </>
  );
}
