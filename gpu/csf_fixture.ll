; Synthetic LLVM IR with the AIR metadata consumed by NativeMali.
; Not compiled by Apple's Metal tools. One 1-D dispatch writes out[i] = i + 7.
define void @host_compute(i32 addrspace(1)* %out, i32 %i) {
  %p = getelementptr i32, i32 addrspace(1)* %out, i32 %i
  %v = add i32 %i, 7
  store i32 %v, i32 addrspace(1)* %p, align 4
  ret void
}

; Three clip-space vertices with a float4 varying for the sibling MTLB.
%Vertex = type { <4 x float>, <4 x float> }
define %Vertex @host_vertex(i32 %id) {
  %right = icmp eq i32 %id, 1
  %top = icmp eq i32 %id, 2
  %x = select i1 %right, float 0.5, float -0.5
  %y = select i1 %top, float 0.5, float -0.5
  %p0 = insertelement <4 x float> <float 0.0, float 0.0, float 0.0, float 1.0>, float %x, i32 0
  %pos = insertelement <4 x float> %p0, float %y, i32 1
  %a = insertvalue %Vertex undef, <4 x float> %pos, 0
  %b = insertvalue %Vertex %a, <4 x float> <float 0.125, float 0.25, float 0.0, float 1.0>, 1
  ret %Vertex %b
}

!air.kernel = !{!0}
!air.vertex = !{!5}
!0 = !{void (i32 addrspace(1)*, i32)* @host_compute, !1, !2}
!1 = !{}
!2 = !{!3, !4}
!3 = !{i32 0, !"air.buffer", !"air.location_index", i32 0, i32 1, !"air.address_space", i32 1, !"air.write"}
!4 = !{i32 1, !"air.thread_position_in_grid", !"air.arg_type_name", !"uint"}
!5 = !{%Vertex (i32)* @host_vertex, !6, !9}
!6 = !{!7, !8}
!7 = !{!"air.position", !"air.arg_type_name", !"float4"}
!8 = !{!"air.vertex_output", !"user(col)", !"air.arg_type_name", !"float4"}
!9 = !{!10}
!10 = !{i32 0, !"air.vertex_id", !"air.arg_type_name", !"uint"}
