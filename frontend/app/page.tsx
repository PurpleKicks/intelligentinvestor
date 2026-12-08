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
          <a href="/results" style={{ color: "#2563EB", fontWeight: 600 }}>
            View the live results dashboard →
          </a>
        </p>
      </div>
      
    </div>
    </>
  );
}
