import supabase from './db-client.js';
export default async function handler(req,res){ res.setHeader('Access-Control-Allow-Origin','*'); res.setHeader('Access-Control-Allow-Methods','GET, POST, PUT, DELETE, OPTIONS'); res.setHeader('Access-Control-Allow-Headers','Content-Type, Authorization'); if(req.method==='OPTIONS') return res.status(204).end(); try{
 if(req.method==='GET'){ const {data,error}=await supabase.from('departments').select('*').order('id'); if(error) throw error; return res.status(200).json(data||[]); }
 if(req.method==='POST'){ const {data,error}=await supabase.from('departments').insert(req.body).select().single(); if(error) throw error; return res.status(201).json(data); }
 if(req.method==='PUT'){ const {id,...u}=req.body; const {data,error}=await supabase.from('departments').update(u).eq('id',id).select().single(); if(error) throw error; return res.status(200).json(data); }
 if(req.method==='DELETE'){ const {error}=await supabase.from('departments').delete().eq('id', req.body.id); if(error) throw error; return res.status(200).json({ok:true}); }
 return res.status(405).json({error:'Method not allowed'}); }catch(err){ return res.status(500).json({error:err.message}); } }
