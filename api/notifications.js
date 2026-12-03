import supabase from './db-client.js';
export default async function handler(req,res){ res.setHeader('Access-Control-Allow-Origin','*'); res.setHeader('Access-Control-Allow-Methods','GET, POST, PUT, DELETE, OPTIONS'); res.setHeader('Access-Control-Allow-Headers','Content-Type, Authorization'); if(req.method==='OPTIONS') return res.status(204).end(); try{
 if(req.method==='GET'){ let q=supabase.from('notifications').select('*').order('created_at',{ascending:false}).limit(50); if(req.query.email) q=q.eq('user_email', req.query.email); const {data,error}=await q; if(error) throw error; return res.status(200).json(data||[]); }
 if(req.method==='POST'){ const {data,error}=await supabase.from('notifications').insert(req.body).select().single(); if(error) throw error; return res.status(201).json(data); }
 if(req.method==='PUT'){ const {data,error}=await supabase.from('notifications').update({is_read:true}).eq('id', req.body.id).select().single(); if(error) throw error; return res.status(200).json(data); }
 return res.status(405).json({error:'Method not allowed'}); }catch(err){ return res.status(500).json({error:err.message}); } }
