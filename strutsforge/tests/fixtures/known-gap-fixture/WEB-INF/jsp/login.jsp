<%@ page contentType="text/html;charset=UTF-8" language="java" %>
<%@ taglib uri="https://www.springframework.org/tags/form" prefix="form" %>
<%@ taglib uri="https://jakarta.ee/jsp/jstl/core" prefix="c" %>
<html>
<head><title>Login</title></head>
<body>
<form:form action="/login" modelAttribute="loginForm">
  <form:input path="username"/>
  <form:password path="password"/>
  <form:errors path="username"/>
  <input type="submit" value="Login"/>
</form:form>
<%-- STRUTSFORGE-GAP:GAP-JSP-TAG-0001 --%>
<logic:forward name="success"/>
</body>
</html>
