"use client"
import React, { useEffect, useState } from 'react'
import CreateRoomModal from './RoomAddModel';
import Link from 'next/link';


function SkeletonCard() {
  return (
    <div className="backdrop-blur-2xl bg-white/[0.02] p-8 rounded-[2rem] border border-white/[0.04] animate-pulse">
      <div className="h-14 w-14 bg-white/[0.04] rounded-2xl mb-6" />
      <div className="h-5 bg-white/[0.04] rounded-full w-3/4 mb-3" />
      <div className="h-4 bg-white/[0.02] rounded-full w-1/2 mb-6" />
      <div className="flex items-center justify-between pt-6 border-t border-white/[0.03]">
        <div className="h-3 bg-white/[0.02] rounded-full w-24" />
        <div className="h-3 bg-white/[0.02] rounded-full w-12" />
      </div>
    </div>
  );
}


const Page = () => {
    const [isModalOpen, setIsModalOpen] = useState(false);
    const [rooms, setRooms] = useState([]);
    const [deleteConfirm, setDeleteConfirm] = useState(null)
    const [isLoading, setIsLoading] = useState(true);

    const handleCreateRoom = async (roomData) => {
        let res = await fetch(`${process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'}/add_rooms`, {
            method: 'POST',
            headers: {
            'Content-Type': 'application/json',
            },
            body: JSON.stringify(roomData)
        });

        let data = await res.json();
        console.log("Room data is ", data);
        if(data.status == "success"){
            setRooms(data.allRooms);
        }
        
    };

    const handleDeleteRoom = async (roomId) => {
        let token = localStorage.getItem('token');
        let res = await fetch(`${process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'}/delete_room`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ token, room_id: roomId })
        });
        let data = await res.json();
        if (data.status === "success") {
            setRooms(prev => prev.filter(r => r.roomId !== roomId));
        }
        setDeleteConfirm(null);
    };

    useEffect(()=>{
        let cancelled = false;
        const token = localStorage.getItem('token');
        if (!token) {
            const id = setTimeout(() => {
                if (!cancelled) setIsLoading(false);
            }, 50);
            return () => { cancelled = true; clearTimeout(id); };
        }

        fetch(`${process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'}/fetch_rooms`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({ token })
        }).then(res => res.json())
        .then(data => {
            if (!cancelled) {
                setRooms(data['allRooms']);
                setIsLoading(false);
            }
            console.log("Data yaha hai", data['allRooms']);
        }).catch(() => {
            if (!cancelled) setIsLoading(false);
        });

        return () => { cancelled = true; };
    }, [])

    return (
        <div className="min-h-screen bg-[#0A0A0F] pt-16 flex">

            {/* SIDEBAR */}
            <aside className="w-64 bg-[#0A0A0F] border-r border-white/[0.03] hidden md:flex flex-col fixed h-[calc(100vh-64px)]">
                <div className="p-6 flex flex-col h-full">
                    <nav className="space-y-1 flex-1">
                        <h2 className="text-[10px] font-bold text-amber-200/40 uppercase tracking-widest mb-4">Workspace</h2>

                        <button className="w-full flex items-center gap-3 px-4 py-3 bg-amber-400/10 text-amber-300 rounded-2xl font-bold border border-amber-400/15">
                            <span className="text-lg">📁</span> My Rooms
                        </button>

                        <button className="w-full flex items-center gap-3 px-4 py-3 text-amber-200/40 hover:bg-white/[0.02] rounded-2xl transition-all">
                            <span className="text-lg">📈</span> Progress
                        </button>
                    </nav>

                    <div className="mt-auto p-4 bg-gradient-to-br from-amber-400/20 to-amber-600/20 rounded-2xl text-amber-100 border border-amber-400/10">
                        <p className="text-xs font-medium opacity-80">Pro Plan</p>
                        <p className="text-sm font-bold">Unlimited PDFs</p>
                    </div>
                </div>
            </aside>

            {/* MAIN CONTENT */}
            <main className="flex-1 md:ml-64 p-6 md:p-10">

                <div className="flex flex-col md:flex-row md:items-end justify-between gap-6 mb-12">
                    <div>
                        <h1 className="text-3xl font-extrabold text-amber-100 tracking-tight">Dashboard</h1>
                        <p className="text-amber-200/50 mt-1">Select a room to start learning with MirajTutor.</p>
                    </div>

                    <button onClick={(e)=>{setIsModalOpen(true); console.log("Clicked");}} className="bg-white text-[#0A0A0F] px-6 py-3 rounded-2xl font-bold shadow-xl shadow-amber-500/20 hover:bg-white/90 hover:-translate-y-0.5 transition-all active:scale-95 flex items-center gap-2 w-fit">
                        <span className="text-xl">+</span> Create New Room
                    </button>
                </div>

                {isLoading ? (
                  <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-8">
                    {Array.from({ length: 6 }).map((_, i) => (
                      <SkeletonCard key={i} />
                    ))}
                  </div>
                ) : rooms.length === 0 ? (
                  <div className="flex flex-col items-center justify-center py-24 text-center">
                    <div className="h-20 w-20 bg-white/[0.03] rounded-full flex items-center justify-center mb-6">
                      <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" strokeWidth={1} stroke="currentColor" className="w-10 h-10 text-amber-200/20">
                        <path strokeLinecap="round" strokeLinejoin="round" d="M12 21a9.004 9.004 0 008.716-6.747M12 21a9.004 9.004 0 01-8.716-6.747M12 21c2.485 0 4.5-4.03 4.5-9S14.485 3 12 3m0 18c-2.485 0-4.5-4.03-4.5-9S9.515 3 12 3m0 0a8.997 8.997 0 017.843 4.582M12 3a8.997 8.997 0 00-7.843 4.582m15.686 0A11.953 11.953 0 0112 10.5c-2.998 0-5.74-1.1-7.843-2.918m15.686 0A8.959 8.959 0 0121 12c0 .778-.099 1.533-.284 2.253m0 0A17.919 17.919 0 0112 16.5c-3.162 0-6.133-.815-8.716-2.247m0 0A9.015 9.015 0 013 12c0-1.605.42-3.113 1.157-4.418" />
                      </svg>
                    </div>
                    <h3 className="text-xl font-bold text-amber-100 mb-2">No rooms yet</h3>
                    <p className="text-amber-200/50 text-sm mb-6">Create your first room to start learning with AI.</p>
                    <button onClick={() => setIsModalOpen(true)} className="bg-white text-[#0A0A0F] px-6 py-3 rounded-2xl font-bold shadow-lg shadow-amber-500/20 hover:bg-white/90 transition-all">
                      + Create Your First Room
                    </button>
                  </div>
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-8">
                    {rooms.map((room, index) => (
                        <RoomCard key={index} room={room} onDelete={() => setDeleteConfirm(room)} />
                    ))}
                  </div>
                )}

                {deleteConfirm && (
                    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#0A0A0F]/80 backdrop-blur-sm p-4">
                        <div className="w-full max-w-sm backdrop-blur-2xl bg-white/[0.02] rounded-2xl shadow-2xl p-6 border border-white/[0.04]">
                            <h3 className="text-lg font-bold text-amber-100 mb-2">Delete Room</h3>
                            <p className="text-amber-200/50 text-sm mb-6">
                                Are you sure you want to delete <span className="font-semibold text-amber-200/80">{deleteConfirm.roomname}</span>? This action cannot be undone.
                            </p>
                            <div className="flex justify-end gap-3">
                                <button onClick={() => setDeleteConfirm(null)} className="px-5 py-2.5 text-amber-200/60 font-medium hover:bg-white/[0.03] rounded-xl transition-colors">Cancel</button>
                                <button onClick={() => handleDeleteRoom(deleteConfirm.roomId)} className="px-5 py-2.5 bg-red-500/80 text-white font-bold rounded-xl hover:bg-red-500/90 shadow-lg shadow-red-500/20 transition-all active:scale-95">Delete</button>
                            </div>
                        </div>
                    </div>
                )}
            </main>
            <CreateRoomModal
                userId=""
                isOpen={isModalOpen}
                onClose={() => setIsModalOpen(false)}
                onCreate={handleCreateRoom}
            />
        </div>
    )
}


function RoomCard({ room, onDelete }) {
  return (
    <div className="relative group/card">
      <Link 
        href={`/dashboard/room?roomId=${room.roomId}`} 
        target="_blank" 
        rel="noopener noreferrer"
        className="block"
      >
        <div className="backdrop-blur-2xl bg-white/[0.02] p-8 rounded-[2rem] border border-white/[0.04] hover:bg-white/[0.04] hover:border-amber-400/20 hover:shadow-2xl hover:shadow-amber-500/5 transition-all cursor-pointer group relative overflow-hidden">
          <div className="absolute top-0 right-0 w-24 h-24 bg-amber-400/5 rounded-bl-full -mr-12 -mt-12 transition-transform group-hover:scale-110"></div>
          
          <div className="relative">
            <div className="h-14 w-14 bg-gradient-to-br from-amber-300 to-amber-500 rounded-2xl flex items-center justify-center text-[#0A0A0F] text-xl font-bold shadow-lg shadow-amber-500/20 mb-6">
              {room.roomname ? room.roomname[0].toUpperCase() : 'R'}
            </div>
            
            <h3 className="text-xl font-bold text-amber-100 group-hover:text-amber-200 transition-colors">
              {room.roomname}
            </h3>
            <p className="text-sm font-medium text-amber-200/40 mb-6">{room.topic}</p>
            
            <div className="flex items-center justify-between pt-6 border-t border-white/[0.03]">
              <div className="flex items-center gap-2">
                 <span className="flex h-2 w-2 rounded-full bg-emerald-400/80"></span>
                 <span className="text-[11px] font-bold text-amber-200/40 uppercase tracking-wider">
                   ID: {room.roomId.substring(0, 8)}...
                 </span>
              </div>
              <span className="text-amber-400 font-bold text-sm group-hover:translate-x-1 transition-transform inline-block">Open →</span>
            </div>
          </div>
        </div>
      </Link>

      <button
        onClick={(e) => { e.stopPropagation(); e.preventDefault(); onDelete(); }}
        className="absolute top-4 right-4 w-8 h-8 flex items-center justify-center bg-white/[0.03] backdrop-blur-sm rounded-full border border-white/[0.04] text-amber-200/40 hover:text-red-400 hover:border-red-400/30 hover:bg-red-400/10 opacity-0 group-hover/card:opacity-100 transition-all shadow-sm"
        title="Delete room"
      >
        <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" strokeWidth={1.5} stroke="currentColor" className="w-4 h-4">
          <path strokeLinecap="round" strokeLinejoin="round" d="M14.74 9l-.346 9m-4.788 0L9.26 9m9.968-3.21c.342.052.682.107 1.022.166m-1.022-.165L18.16 19.673a2.25 2.25 0 01-2.244 2.077H8.084a2.25 2.25 0 01-2.244-2.077L4.772 5.79m14.456 0a48.108 48.108 0 00-3.478-.397m-12 .562c.34-.059.68-.114 1.022-.165m0 0a48.11 48.11 0 013.478-.397m7.5 0v-.916c0-1.18-.91-2.164-2.09-2.201a51.964 51.964 0 00-3.32 0c-1.18.037-2.09 1.022-2.09 2.201v.916m7.5 0a48.667 48.667 0 00-7.5 0" />
        </svg>
      </button>
    </div>
  );
}

export default Page
