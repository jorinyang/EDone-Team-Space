import {Status,Obj} from './lib'
export const projectStates:Obj={planned:'已排期',active:'进行中',review:'待核实',completed:'已完成',archived:'已归档'}
export const projectTones:Obj={planned:'blue',active:'green',review:'amber',completed:'green',archived:''}
export function ProjectBadge({status}:{status:string}){return <Status tone={projectTones[status]}>{projectStates[status]||status}</Status>}
