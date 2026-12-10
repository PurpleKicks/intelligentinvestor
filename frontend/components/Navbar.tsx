'use client'
import PrimaryButton from "@/elements/primaryButton";
import './components.css'


export default function Navbar() {
    return (
        <>
        <div className="navbar">
            <h1 className="brandName">Intelligent Investor</h1>
        <span >
            <PrimaryButton name={"Open dashboard"} destination="/sectors"/>
            </span>
        </div>
        </>
    );

}