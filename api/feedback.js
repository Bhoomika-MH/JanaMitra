import supabase from './db-client.js';
export default async function handler(req,res){ res.setHeader('Access-Control-Allow-Origin','*'); res.setHeader('Access-Control-Allow-Methods','GET, POST, PUT, DELETE, OPTIONS'); res.setHeader('Access-Control-Allow-Headers','Content-Type, Authorization'); if(req.method==='OPTIONS') return res.status(204).end(); try{
 if(req.method==='GET'){ const {data,error}=await supabase.from('feedback').select('*').order('created_at',{ascending:false}); if(error) throw error; return res.status(200).json(data||[]); }
 if(req.method==='POST'){ const {data,error}=await supabase.from('feedback').insert(req.body).select().single(); if(error) throw error; if(req.body.verified===false){ await supabase.from('complaints').update({status:'Reopened'}).eq('id', req.body.complaint_id); } return res.status(201).json(data); }
 return res.status(405).json({error:'Method not allowed'}); }catch(err){ return res.status(500).json({error:err.message}); } }
